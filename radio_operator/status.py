"""Read-only, bounded status observations for the radio plugin."""

from __future__ import annotations

from dataclasses import asdict
from typing import Callable
from urllib.request import Request, urlopen

from .config import RadioConfig
from .rigctl import RigctlClient, RigctlError
from .state import operation_coordinator

Probe = Callable[[], bool | None]


def _http_probe(url: str, timeout: float = 1.0) -> bool:
    try:
        with urlopen(Request(url, method="GET"), timeout=timeout) as response:
            response.read(1)
            return 200 <= response.status < 400
    except Exception:
        return False


def inspect_status(
    config: RadioConfig,
    *,
    client: RigctlClient | None = None,
    sdrpp_process_probe: Probe | None = None,
    dump1090_process_probe: Probe | None = None,
    dump1090_http_probe: Probe | None = None,
) -> tuple[dict, list[str]]:
    """Return observations without starting, stopping, or tuning anything."""
    client = client or RigctlClient(config.rigctl_host, config.rigctl_port)
    warnings = list(config.warnings)
    sdrpp_process = sdrpp_process_probe() if sdrpp_process_probe else None
    dump1090_process = dump1090_process_probe() if dump1090_process_probe else None
    http_reachable = (
        dump1090_http_probe()
        if dump1090_http_probe
        else _http_probe(config.dump1090_http_url)
    )
    tuning = None
    rigctl_reachable = False
    try:
        tuning = asdict(client.get_tuning())
        rigctl_reachable = True
    except RigctlError as exc:
        warnings.append(str(exc))

    owner = operation_coordinator.owner
    if owner == "recording":
        active_consumer = "sdrpp_recording"
    elif owner == "adsb":
        active_consumer = "plugin_owned_dump1090"
    else:
        active_consumer = "unknown"
        warnings.append("Active tuner ownership cannot be proven from process names alone.")

    return {
        "sdrpp": {
            "process_detected": sdrpp_process,
            "rigctl_reachable": rigctl_reachable,
            "tuning": tuning,
        },
        "dump1090": {
            "process_detected": dump1090_process,
            "http_reachable": http_reachable,
            "plugin_owned_child": owner == "adsb",
        },
        "active_consumer": active_consumer,
    }, warnings
