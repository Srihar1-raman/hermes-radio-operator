"""Strict, read-only plugin configuration loading and validation."""

from __future__ import annotations

import ipaddress
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit

PLUGIN_ID = "hermes-radio-operator"
ALLOWED_KEYS = {
    "rigctl_host",
    "rigctl_port",
    "dump1090_path",
    "dump1090_http_url",
    "allow_legacy_dump1090_all_interfaces",
    "recordings_dir",
    "receiver",
    "presets",
}
MODES = frozenset({"AM", "FM", "NFM", "WFM", "DSB", "USB", "LSB", "CW", "RAW"})
MIN_FREQUENCY_HZ = 100_000
MAX_FREQUENCY_HZ = 2_000_000_000
MIN_BANDWIDTH_HZ = 100
MAX_BANDWIDTH_HZ = 500_000
PRESET_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class ConfigError(ValueError):
    """Configuration is unsafe or malformed and must fail closed."""


@dataclass(frozen=True)
class ReceiverLocation:
    latitude: float | None = None
    longitude: float | None = None


@dataclass(frozen=True)
class Preset:
    frequency_hz: int
    mode: str
    bandwidth_hz: int


@dataclass(frozen=True)
class RadioConfig:
    rigctl_host: str = "127.0.0.1"
    rigctl_port: int = 4532
    dump1090_path: Path | None = None
    dump1090_http_url: str = "http://127.0.0.1:8080/data.json"
    allow_legacy_dump1090_all_interfaces: bool = False
    recordings_dir: Path | None = None
    receiver: ReceiverLocation = field(default_factory=ReceiverLocation)
    presets: Mapping[str, Preset] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()


def _hermes_config() -> Mapping[str, Any]:
    """Import Hermes only when runtime configuration is actually requested."""
    try:
        from hermes_cli.config import load_config as load_hermes_config
    except ImportError as exc:
        raise ConfigError("Hermes configuration API is unavailable.") from exc
    loaded = load_hermes_config()
    if not isinstance(loaded, Mapping):
        raise ConfigError("Hermes config.yaml root must be a mapping.")
    return loaded


def _plugin_section(root: Mapping[str, Any]) -> Mapping[str, Any]:
    plugins = root.get("plugins", {})
    if not isinstance(plugins, Mapping):
        raise ConfigError("plugins must be a mapping.")
    entries = plugins.get("entries", {})
    if not isinstance(entries, Mapping):
        raise ConfigError("plugins.entries must be a mapping.")
    entry = entries.get(PLUGIN_ID, {})
    if not isinstance(entry, Mapping):
        raise ConfigError(f"plugins.entries.{PLUGIN_ID} must be a mapping.")
    section = entry.get("config", {})
    if not isinstance(section, Mapping):
        raise ConfigError(f"plugins.entries.{PLUGIN_ID}.config must be a mapping.")
    return section


def _loopback_host(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{label} must be a non-empty loopback IP address.")
    try:
        address = ipaddress.ip_address(value.strip())
    except ValueError as exc:
        raise ConfigError(f"{label} must be a loopback IP address, not a hostname.") from exc
    if not address.is_loopback:
        raise ConfigError(f"{label} must be loopback; remote radio control is rejected.")
    return str(address)


def _absolute_path(value: Any, label: str, *, executable: bool = False) -> Path | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{label} must be an absolute path.")
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ConfigError(f"{label} must be an absolute path.")
    if not path.exists():
        raise ConfigError(f"{label} does not exist.")
    if executable and (not path.is_file() or not os.access(path, os.X_OK)):
        raise ConfigError(f"{label} exists but is not an executable file.")
    if not executable and not path.is_dir():
        raise ConfigError(f"{label} exists but is not a directory.")
    return path


def _http_url(value: Any) -> str:
    if not isinstance(value, str):
        raise ConfigError("dump1090_http_url must be a string.")
    parsed = urlsplit(value)
    if parsed.scheme != "http" or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ConfigError("dump1090_http_url must be a plain loopback HTTP URL.")
    if not parsed.hostname:
        raise ConfigError("dump1090_http_url must include a loopback host.")
    _loopback_host(parsed.hostname, "dump1090_http_url host")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ConfigError("dump1090_http_url contains an invalid port.") from exc
    if port is not None and not 1 <= port <= 65535:
        raise ConfigError("dump1090_http_url port must be between 1 and 65535.")
    if not parsed.path:
        raise ConfigError("dump1090_http_url must include an endpoint path.")
    return value


def _receiver(value: Any) -> ReceiverLocation:
    if value is None:
        return ReceiverLocation()
    if not isinstance(value, Mapping) or set(value) - {"latitude", "longitude"}:
        raise ConfigError("receiver must contain only latitude and longitude.")
    latitude = value.get("latitude")
    longitude = value.get("longitude")
    if (latitude is None) != (longitude is None):
        raise ConfigError("receiver latitude and longitude must both be set or both be null.")
    if latitude is None:
        return ReceiverLocation()
    if isinstance(latitude, bool) or not isinstance(latitude, (int, float)) or not -90 <= latitude <= 90:
        raise ConfigError("receiver.latitude must be a number between -90 and 90.")
    if isinstance(longitude, bool) or not isinstance(longitude, (int, float)) or not -180 <= longitude <= 180:
        raise ConfigError("receiver.longitude must be a number between -180 and 180.")
    return ReceiverLocation(float(latitude), float(longitude))


def _presets(value: Any) -> dict[str, Preset]:
    if not isinstance(value, Mapping):
        raise ConfigError("presets must be a mapping.")
    result: dict[str, Preset] = {}
    for name, item in value.items():
        if (
            not isinstance(name, str)
            or len(name) > 128
            or not PRESET_NAME_RE.fullmatch(name)
        ):
            raise ConfigError(
                "preset names must match ^[A-Za-z0-9][A-Za-z0-9_.-]*$ and be at most 128 characters."
            )
        if not isinstance(item, Mapping) or set(item) != {"frequency_hz", "mode", "bandwidth_hz"}:
            raise ConfigError(
                f"preset '{name}' must contain exactly frequency_hz, mode, and bandwidth_hz."
            )
        frequency = item["frequency_hz"]
        bandwidth = item["bandwidth_hz"]
        mode = item["mode"]
        if (
            isinstance(frequency, bool)
            or not isinstance(frequency, int)
            or not MIN_FREQUENCY_HZ <= frequency <= MAX_FREQUENCY_HZ
        ):
            raise ConfigError(
                f"preset '{name}' frequency_hz must be an integer between "
                f"{MIN_FREQUENCY_HZ} and {MAX_FREQUENCY_HZ}."
            )
        if (
            isinstance(bandwidth, bool)
            or not isinstance(bandwidth, int)
            or not MIN_BANDWIDTH_HZ <= bandwidth <= MAX_BANDWIDTH_HZ
        ):
            raise ConfigError(
                f"preset '{name}' bandwidth_hz must be an integer between "
                f"{MIN_BANDWIDTH_HZ} and {MAX_BANDWIDTH_HZ}."
            )
        if not isinstance(mode, str) or mode.upper() not in MODES:
            raise ConfigError(f"preset '{name}' mode must be one of {', '.join(sorted(MODES))}.")
        result[name] = Preset(frequency, mode.upper(), bandwidth)
    return result


def load_config(root: Mapping[str, Any] | None = None) -> RadioConfig:
    """Load without mutation; *root* permits isolated unit testing."""
    section = _plugin_section(_hermes_config() if root is None else root)
    unknown = set(section) - ALLOWED_KEYS
    if unknown:
        raise ConfigError(f"Unknown radio config keys: {', '.join(sorted(unknown))}.")

    host = _loopback_host(section.get("rigctl_host", "127.0.0.1"), "rigctl_host")
    port = section.get("rigctl_port", 4532)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ConfigError("rigctl_port must be an integer between 1 and 65535.")
    dump_path = _absolute_path(section.get("dump1090_path"), "dump1090_path", executable=True)
    allow_legacy = section.get("allow_legacy_dump1090_all_interfaces", False)
    if not isinstance(allow_legacy, bool):
        raise ConfigError("allow_legacy_dump1090_all_interfaces must be a boolean.")
    recordings = _absolute_path(section.get("recordings_dir"), "recordings_dir")
    warnings: list[str] = []
    if dump_path is None:
        warnings.append("dump1090_path is not configured; managed ADS-B launch is unavailable.")
    if recordings is None:
        warnings.append("recordings_dir is not configured; verified recording is unavailable.")

    return RadioConfig(
        rigctl_host=host,
        rigctl_port=port,
        dump1090_path=dump_path,
        dump1090_http_url=_http_url(
            section.get("dump1090_http_url", "http://127.0.0.1:8080/data.json")
        ),
        allow_legacy_dump1090_all_interfaces=allow_legacy,
        recordings_dir=recordings,
        receiver=_receiver(section.get("receiver")),
        presets=_presets(section.get("presets", {})),
        warnings=tuple(warnings),
    )
