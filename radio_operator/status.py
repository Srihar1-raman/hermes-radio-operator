"""Read-only, bounded status observations for the radio plugin."""

from __future__ import annotations

import subprocess
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict
from typing import Callable, Sequence
from urllib.request import Request, urlopen

from . import __version__
from .config import RadioConfig
from .rigctl import RigctlClient, RigctlError
from .state import operation_coordinator

Probe = Callable[[], bool | None]
Runner = Callable[..., subprocess.CompletedProcess]
PROCESS_PROBE_TIMEOUT = 0.25
NETWORK_PROBE_TIMEOUT = 0.75


def process_probe(names: Sequence[str], *, runner: Runner = subprocess.run) -> bool | None:
    """Conservatively detect exact process names using bounded, shell-free pgrep."""
    saw_definitive_result = False
    for name in names:
        try:
            result = runner(
                ["pgrep", "-x", name],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=PROCESS_PROBE_TIMEOUT,
                check=False,
                shell=False,
            )
        except (FileNotFoundError, PermissionError, subprocess.TimeoutExpired, OSError):
            return None
        if result.returncode == 0:
            return True
        if result.returncode == 1:
            saw_definitive_result = True
        else:
            return None
    return False if saw_definitive_result else None


def _http_probe(url: str, timeout: float = NETWORK_PROBE_TIMEOUT) -> bool:
    try:
        with urlopen(Request(url, method="GET"), timeout=timeout) as response:
            response.read(1)
            return 200 <= response.status < 400
    except Exception:
        return False


def _probe_result(future: Future, label: str, warnings: list[str]) -> bool | None:
    try:
        value = future.result()
    except Exception:
        warnings.append(f"{label} probe failed; status is unknown.")
        return None
    if value not in (True, False, None):
        warnings.append(f"{label} probe returned an invalid result; status is unknown.")
        return None
    if value is None:
        warnings.append(f"{label} probe is unavailable; status is unknown.")
    return value


def _consumer(
    owner: str | None,
    *,
    rigctl: bool,
    sdrpp_process: bool | None,
    dump_process: bool | None,
    dump_http: bool | None,
    warnings: list[str],
) -> str:
    if owner == "recording":
        return "sdrpp"
    if owner == "adsb":
        return "dump1090"
    sdrpp_evidence = rigctl and sdrpp_process is True
    dump_evidence = dump_http is True
    if sdrpp_evidence and dump_evidence:
        warnings.append("Both SDR++ and dump1090 appear active; tuner ownership is ambiguous.")
        return "unknown"
    if dump_evidence:
        return "dump1090"
    if sdrpp_evidence:
        return "sdrpp"
    if not rigctl and sdrpp_process is False and dump_process is False and dump_http is False:
        return "none"
    warnings.append("Active tuner ownership cannot be proven from process names alone.")
    return "unknown"


def inspect_status(
    config: RadioConfig,
    *,
    client: RigctlClient | None = None,
    sdrpp_process_probe: Probe | None = None,
    dump1090_process_probe: Probe | None = None,
    dump1090_http_probe: Probe | None = None,
    subprocess_runner: Runner = subprocess.run,
) -> tuple[dict, list[str]]:
    """Return concurrent observations without starting, stopping, or tuning."""
    client = client or RigctlClient(
        config.rigctl_host, config.rigctl_port, timeout=NETWORK_PROBE_TIMEOUT
    )
    warnings = list(config.warnings)
    sdrpp_probe = sdrpp_process_probe or (
        lambda: process_probe(("SDR++", "sdrpp"), runner=subprocess_runner)
    )
    dump_probe = dump1090_process_probe or (
        lambda: process_probe(("dump1090",), runner=subprocess_runner)
    )
    http_probe = dump1090_http_probe or (lambda: _http_probe(config.dump1090_http_url))

    def tuning_probe():
        try:
            return True, asdict(client.get_tuning()), None
        except RigctlError as exc:
            return False, None, str(exc)

    # Longest branch is two bounded Rigctl exchanges (<=1.5 s); other probes run beside it.
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="radio-status") as executor:
        sdrpp_future = executor.submit(sdrpp_probe)
        dump_future = executor.submit(dump_probe)
        http_future = executor.submit(http_probe)
        tuning_future = executor.submit(tuning_probe)
        sdrpp_process = _probe_result(sdrpp_future, "SDR++ process", warnings)
        dump_process = _probe_result(dump_future, "dump1090 process", warnings)
        http_reachable = _probe_result(http_future, "dump1090 HTTP", warnings)
        rigctl_reachable, tuning, rigctl_warning = tuning_future.result()

    if rigctl_warning:
        warnings.append(rigctl_warning)
    owner = operation_coordinator.owner
    active_consumer = _consumer(
        owner,
        rigctl=rigctl_reachable,
        sdrpp_process=sdrpp_process,
        dump_process=dump_process,
        dump_http=http_reachable,
        warnings=warnings,
    )
    return {
        "plugin_version": __version__,
        "sdrpp": {
            "process_detected": sdrpp_process,
            "rigctl_reachable": rigctl_reachable,
            "rigctl_host": config.rigctl_host,
            "rigctl_port": config.rigctl_port,
            "tuning": tuning,
        },
        "dump1090": {
            "process_detected": dump_process,
            "http_reachable": http_reachable,
            "plugin_owned_child": owner == "adsb",
        },
        "active_consumer": active_consumer,
    }, warnings
