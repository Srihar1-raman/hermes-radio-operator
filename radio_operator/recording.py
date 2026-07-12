"""Bounded SDR++ audio recording with filesystem verification."""

from __future__ import annotations

import os
import stat
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from radio_operator.rigctl import RigctlClient, Tuning
from radio_operator.state import OperationCoordinator, operation_coordinator


class RecordingError(RuntimeError):
    code = "recording_error"

    def __init__(self, message: str, *, warnings: tuple[str, ...] = ()):
        self.warnings = warnings
        super().__init__(message)


class RecordingNotConfigured(RecordingError):
    code = "recording_not_configured"


class RecordingUnverified(RecordingError):
    code = "recording_unverified"


class RecordingCleanupError(RecordingError):
    code = "recording_cleanup_failed"


@dataclass(frozen=True)
class VerifiedRecording:
    path: Path
    size_bytes: int
    duration_seconds: int
    recorded_tuning: Tuning
    restored_tuning: Tuning | None


@dataclass(frozen=True)
class _Entry:
    name: str
    identity: tuple[int, int]
    size: int
    regular: bool
    symlink: bool


def _snapshot(root: Path) -> dict[str, _Entry]:
    entries: dict[str, _Entry] = {}
    try:
        children = list(root.iterdir())
    except OSError as exc:
        raise RecordingUnverified("Could not inspect the configured recordings directory.") from exc
    for path in children:
        try:
            info = path.lstat()
        except OSError:
            continue
        entries[path.name] = _Entry(
            name=path.name,
            identity=(info.st_dev, info.st_ino),
            size=info.st_size,
            regular=stat.S_ISREG(info.st_mode),
            symlink=stat.S_ISLNK(info.st_mode),
        )
    return entries


def _candidate_warnings(entries: list[_Entry]) -> tuple[str, ...]:
    if not entries:
        return ("No new non-empty WAV file was verified.",)
    return tuple(
        f"Unverified candidate {entry.name!r}: size_bytes={entry.size}, "
        f"regular={entry.regular}, symlink={entry.symlink}."
        for entry in entries
    )


def _find_candidates(root: Path, before: dict[str, _Entry]) -> tuple[list[tuple[Path, _Entry]], list[_Entry]]:
    after = _snapshot(root)
    previous_identities = {entry.identity for entry in before.values()}
    observed_new = [entry for entry in after.values() if entry.identity not in previous_identities]
    valid: list[tuple[Path, _Entry]] = []
    root_resolved = root.resolve(strict=True)
    for entry in observed_new:
        path = root / entry.name
        if path.suffix.lower() != ".wav" or entry.symlink or not entry.regular or entry.size <= 0:
            continue
        try:
            resolved = path.resolve(strict=True)
            if os.path.commonpath((str(root_resolved), str(resolved))) != str(root_resolved):
                continue
        except (OSError, ValueError):
            continue
        valid.append((resolved, entry))
    return valid, observed_new


def record_audio(
    *,
    client: RigctlClient,
    recordings_dir: Path | None,
    duration_seconds: int,
    requested_tuning: Tuning | None = None,
    restore_tuning: bool = True,
    coordinator: OperationCoordinator = operation_coordinator,
    sleeper: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
    settle_seconds: float = 1.0,
    settle_interval: float = 0.1,
) -> VerifiedRecording:
    """Record one snippet and return only after exactly one WAV is proven."""
    if recordings_dir is None:
        raise RecordingNotConfigured("recordings_dir is not configured.")
    if isinstance(duration_seconds, bool) or not isinstance(duration_seconds, int) or not 1 <= duration_seconds <= 60:
        raise ValueError("duration_seconds must be an integer between 1 and 60")
    if not isinstance(restore_tuning, bool):
        raise ValueError("restore_tuning must be a boolean")
    try:
        root = recordings_dir.resolve(strict=True)
    except OSError as exc:
        raise RecordingNotConfigured(
            "recordings_dir does not exist or cannot be accessed."
        ) from exc
    if not root.is_dir():
        raise RecordingNotConfigured("recordings_dir must be an existing directory.")

    with coordinator.acquire("recording"):
        saved = client.get_tuning()
        recorded = saved
        primary_error: BaseException | None = None
        stop_error: BaseException | None = None
        restore_error: BaseException | None = None
        result: VerifiedRecording | None = None
        try:
            if requested_tuning is not None:
                recorded = client.tune(requested_tuning, start_reception=True)
            before = _snapshot(root)
            try:
                # Once start is attempted, stop is mandatory even when start raises:
                # the remote side may have begun recording before the failure arrived.
                client.start_recording()
                sleeper(float(duration_seconds))
            finally:
                try:
                    client.stop_recording()
                except BaseException as exc:
                    stop_error = exc

            deadline = monotonic() + max(0.0, settle_seconds)
            valid, observed = _find_candidates(root, before)
            while len(valid) != 1 and monotonic() < deadline:
                sleeper(min(settle_interval, max(0.0, deadline - monotonic())))
                valid, observed = _find_candidates(root, before)
            if len(valid) != 1:
                raise RecordingUnverified(
                    f"Expected exactly one new non-empty WAV file; verified {len(valid)}.",
                    warnings=_candidate_warnings(observed),
                )
            path, entry = valid[0]
            result = VerifiedRecording(path, entry.size, duration_seconds, recorded, None)
        except BaseException as exc:
            primary_error = exc
        finally:
            if restore_tuning:
                try:
                    restored = client.tune(saved, start_reception=False)
                    if result is not None:
                        result = VerifiedRecording(
                            result.path, result.size_bytes, result.duration_seconds,
                            result.recorded_tuning, restored,
                        )
                except BaseException as exc:
                    restore_error = exc

        if stop_error is not None or restore_error is not None:
            warnings: list[str] = []
            if stop_error is not None:
                warnings.append("cleanup.recorder_stop_failed")
            if restore_error is not None:
                warnings.append("cleanup.tuning_restore_failed")
            if primary_error is not None:
                warnings.append("recording.primary_operation_failed")
            if result is not None:
                warnings.append(
                    f"recording.file_verified name={result.path.name!r} size_bytes={result.size_bytes}"
                )
            cause = stop_error if stop_error is not None else restore_error
            raise RecordingCleanupError(
                "Recording cleanup was incomplete.", warnings=tuple(warnings)
            ) from cause
        if primary_error is not None:
            raise primary_error
        assert result is not None
        return result
