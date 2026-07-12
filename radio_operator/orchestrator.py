"""Single-tuner handoff between SDR++ and an exact plugin-owned dump1090 child."""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from .adsb import (
    AdsbCleanupError, AdsbError, AdsbUnavailable, Aircraft,
    LegacyDump1090ExposureNotAllowed, add_distances, fetch_aircraft,
    merge_samples, utc_now,
)
from .rigctl import RigctlClient, Tuning
from .state import OperationCoordinator, operation_coordinator


@dataclass(frozen=True)
class AdsbSnapshot:
    aircraft: tuple[Aircraft, ...]
    source: str
    started_at: datetime
    ended_at: datetime
    decoder_ownership: str
    restored_tuning: Tuning | None
    warnings: tuple[str, ...] = ()


def _merge_warnings(*groups: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    """Merge warning groups in precedence order without duplicates."""
    return tuple(dict.fromkeys(item for group in groups for item in group))


def snapshot_data(snapshot: AdsbSnapshot) -> dict[str, object]:
    """Return the sanitized public observation facts, including returned-set metrics."""
    aircraft = [item.to_dict() for item in snapshot.aircraft]
    positioned = [item for item in snapshot.aircraft if item.latitude is not None and item.longitude is not None]
    with_distance = [item for item in positioned if item.distance_km is not None]
    closest = min(with_distance, key=lambda item: (item.distance_km, item.icao)) if with_distance else None
    return {
        "aircraft": aircraft,
        "aircraft_count": len(aircraft),
        "positioned_aircraft_count": len(positioned),
        "closest_aircraft": None if closest is None else closest.to_dict(),
        "source": snapshot.source,
        "started_at": snapshot.started_at.isoformat(),
        "ended_at": snapshot.ended_at.isoformat(),
        "decoder_ownership": snapshot.decoder_ownership,
        "restored_tuning": None if snapshot.restored_tuning is None else {
            "frequency_hz": snapshot.restored_tuning.frequency_hz,
            "mode": snapshot.restored_tuning.mode,
            "bandwidth_hz": snapshot.restored_tuning.bandwidth_hz,
        },
    }


def _managed_http_port(http_url: str) -> int:
    parsed = urlsplit(http_url)
    # RadioConfig already rejects non-loopback URLs. Antirez dump1090 exposes
    # an IPv4 HTTP listener, so an IPv6-only loopback endpoint cannot become
    # ready and must fail closed rather than silently changing the host.
    if parsed.hostname != "127.0.0.1":
        raise AdsbUnavailable(
            "Managed Antirez dump1090 requires an IPv4 127.0.0.1 HTTP endpoint."
        )
    if parsed.path != "/data.json":
        raise AdsbUnavailable(
            "Managed Antirez dump1090 requires dump1090_http_url path /data.json."
        )
    return parsed.port or 80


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
    allow_legacy_dump1090_all_interfaces: bool = False,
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
    if not isinstance(allow_legacy_dump1090_all_interfaces, bool):
        raise ValueError("allow_legacy_dump1090_all_interfaces must be a boolean")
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
        security_warnings: list[str] = []
        result: AdsbSnapshot | None = None
        try:
            try:
                first_sample = fetch()
                ownership = "user"
                security_warnings = ["security.user_owned_decoder_binding_not_verified"]
            except AdsbUnavailable:
                if dump1090_path is None:
                    raise AdsbUnavailable(
                        "dump1090 is unavailable and dump1090_path is not configured."
                    )
                if not allow_legacy_dump1090_all_interfaces:
                    raise LegacyDump1090ExposureNotAllowed(
                        "Managed launch is disabled because original Antirez dump1090 --net "
                        "binds HTTP/raw/SBS listeners to all interfaces. Set "
                        "allow_legacy_dump1090_all_interfaces=true only on a trusted, "
                        "firewall-protected network to opt in."
                    )
                ownership = "plugin"
                security_warnings = ["security.legacy_dump1090_binds_all_interfaces"]
                http_port = _managed_http_port(http_url)
                saved = client.get_tuning()
                client.stop_reception()
                # SDR++ acknowledges stop before macOS always releases the USB
                # interface. Give the RTL-SDR driver a brief handoff window so
                # dump1090 does not intermittently exit with a busy device.
                sleeper(1.0)
                child = popen(
                    [str(dump1090_path), "--interactive", "--net", "--net-http-port", str(http_port)],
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
            warnings: list[str] = security_warnings
            positioned = [item for item in normalized if item.latitude is not None and item.longitude is not None]
            if receiver_latitude is None or receiver_longitude is None:
                warnings.append(
                    "closest_aircraft is unavailable; configure receiver latitude and longitude."
                )
            elif not positioned:
                warnings.append(
                    "closest_aircraft is unavailable; returned aircraft have no decoded positions."
                )
            result = AdsbSnapshot(
                tuple(normalized), http_url, started, clock(), ownership, None, tuple(warnings)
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
            warnings: list[str] = list(result.warnings if result is not None else security_warnings)
            warnings.extend(cleanup_warnings)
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
            raise AdsbCleanupError(
                "ADS-B cleanup or SDR++ restoration was incomplete.",
                warnings=_merge_warnings(warnings),
                partial_data=None if result is None else snapshot_data(result),
            ) from cause
        if primary_error is not None:
            if isinstance(primary_error, AdsbError) and security_warnings:
                primary_error.warnings = tuple(
                    dict.fromkeys((*primary_error.warnings, *security_warnings))
                )
            raise primary_error
        assert result is not None
        if cleanup_warnings:
            result = AdsbSnapshot(
                result.aircraft, result.source, result.started_at, result.ended_at,
                result.decoder_ownership, result.restored_tuning,
                _merge_warnings(result.warnings, cleanup_warnings),
            )
        return result
