"""Single-tuner handoff between SDR++ and an exact plugin-owned dump1090 child."""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from radio_operator.adsb import (
    AdsbCleanupError, AdsbError, AdsbUnavailable, Aircraft, add_distances,
    fetch_aircraft, merge_samples, utc_now,
)
from radio_operator.rigctl import RigctlClient, Tuning
from radio_operator.state import OperationCoordinator, operation_coordinator


@dataclass(frozen=True)
class AdsbSnapshot:
    aircraft: tuple[Aircraft, ...]
    source: str
    started_at: datetime
    ended_at: datetime
    decoder_ownership: str
    restored_tuning: Tuning | None
    warnings: tuple[str, ...] = ()


def _stop_child(child: subprocess.Popen[bytes], *, wait_timeout: float) -> tuple[str, ...]:
    warnings: list[str] = []
    if child.poll() is not None:
        return ()
    try:
        child.terminate()
    except OSError:
        warnings.append("cleanup.dump1090_terminate_failed")
        try:
            child.kill()
            child.wait(timeout=wait_timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AdsbCleanupError(
                "Plugin-owned dump1090 child could not be stopped.",
                warnings=tuple(warnings + ["cleanup.dump1090_kill_failed"]),
            ) from exc
        return tuple(warnings)
    try:
        child.wait(timeout=wait_timeout)
    except subprocess.TimeoutExpired:
        warnings.append("cleanup.dump1090_terminate_timed_out")
        try:
            child.kill()
        except OSError as exc:
            raise AdsbCleanupError(
                "Plugin-owned dump1090 child could not be killed.",
                warnings=tuple(warnings + ["cleanup.dump1090_kill_failed"]),
            ) from exc
        try:
            child.wait(timeout=wait_timeout)
        except subprocess.TimeoutExpired as exc:
            raise AdsbCleanupError(
                "Plugin-owned dump1090 child did not exit after kill.",
                warnings=tuple(warnings + ["cleanup.dump1090_kill_timed_out"]),
            ) from exc
    return tuple(warnings)


def take_adsb_snapshot(
    *, client: RigctlClient, dump1090_path: Path | None, http_url: str,
    receiver_latitude: float | None, receiver_longitude: float | None,
    observation_seconds: int, limit: int, restore_sdrpp: bool,
    coordinator: OperationCoordinator = operation_coordinator,
    fetcher: Callable[[], list[Aircraft]] | None = None,
    popen: Callable[..., subprocess.Popen[bytes]] = subprocess.Popen,
    sleeper: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
    clock: Callable[[], datetime] = utc_now,
    startup_timeout: float = 5.0, poll_interval: float = 0.25,
    observation_interval: float = 1.0, child_wait_timeout: float = 2.0,
) -> AdsbSnapshot:
    if isinstance(observation_seconds, bool) or not isinstance(observation_seconds, int) or not 5 <= observation_seconds <= 60:
        raise ValueError("observation_seconds must be an integer between 5 and 60")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
        raise ValueError("limit must be an integer between 1 and 50")
    if not isinstance(restore_sdrpp, bool):
        raise ValueError("restore_sdrpp must be a boolean")
    fetch = fetcher or (lambda: fetch_aircraft(http_url))

    with coordinator.acquire("adsb"):
        started = clock()
        child: subprocess.Popen[bytes] | None = None
        saved: Tuning | None = None
        restored: Tuning | None = None
        primary_error: BaseException | None = None
        cleanup_error: BaseException | None = None
        restore_error: BaseException | None = None
        cleanup_warnings: list[str] = []
        result: AdsbSnapshot | None = None
        try:
            try:
                first_sample = fetch()
                ownership = "user"
            except AdsbUnavailable:
                if dump1090_path is None:
                    raise AdsbUnavailable(
                        "dump1090 is unavailable and dump1090_path is not configured."
                    )
                ownership = "plugin"
                saved = client.get_tuning()
                client.stop_reception()
                child = popen(
                    [str(dump1090_path), "--interactive", "--net"],
                    shell=False,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                deadline = monotonic() + startup_timeout
                while True:
                    if child.poll() is not None:
                        raise AdsbUnavailable("Plugin-owned dump1090 exited before HTTP readiness.")
                    try:
                        first_sample = fetch()
                        break
                    except AdsbUnavailable:
                        if monotonic() >= deadline:
                            raise AdsbUnavailable("Timed out waiting for dump1090 HTTP readiness.")
                        sleeper(min(poll_interval, max(0.0, deadline - monotonic())))

            samples = [first_sample]
            deadline = monotonic() + observation_seconds
            while monotonic() < deadline:
                sleeper(min(observation_interval, max(0.0, deadline - monotonic())))
                samples.append(fetch())
            normalized = add_distances(
                merge_samples(samples), receiver_latitude, receiver_longitude
            )[:limit]
            result = AdsbSnapshot(
                tuple(normalized), http_url, started, clock(), ownership, None
            )
        except BaseException as exc:
            primary_error = exc
        finally:
            if child is not None:
                try:
                    cleanup_warnings.extend(_stop_child(child, wait_timeout=child_wait_timeout))
                except BaseException as exc:
                    cleanup_error = exc
            if restore_sdrpp and saved is not None:
                try:
                    restored = client.tune(saved, start_reception=False)
                    client.start_reception()
                    if result is not None:
                        result = AdsbSnapshot(
                            result.aircraft, result.source, result.started_at, result.ended_at,
                            result.decoder_ownership, restored, result.warnings,
                        )
                except BaseException as exc:
                    restore_error = exc

        if cleanup_error is not None or restore_error is not None:
            warnings = cleanup_warnings.copy()
            if cleanup_error is not None:
                if isinstance(cleanup_error, AdsbError):
                    warnings.extend(cleanup_error.warnings)
                warnings.append("cleanup.dump1090_failed")
            if restore_error is not None:
                warnings.append("cleanup.sdrpp_restore_failed")
            if primary_error is not None:
                warnings.append("adsb.primary_operation_failed")
            if result is not None:
                warnings.append(f"adsb.partial_aircraft_count={len(result.aircraft)}")
            cause = cleanup_error if cleanup_error is not None else restore_error
            raise AdsbCleanupError("ADS-B cleanup or SDR++ restoration was incomplete.", warnings=tuple(warnings)) from cause
        if primary_error is not None:
            raise primary_error
        assert result is not None
        if cleanup_warnings:
            result = AdsbSnapshot(
                result.aircraft, result.source, result.started_at, result.ended_at,
                result.decoder_ownership, result.restored_tuning, tuple(cleanup_warnings),
            )
        return result
