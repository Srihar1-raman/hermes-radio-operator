"""Defensive Antirez dump1090 HTTP parsing and observation merging."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from typing import Callable, Iterable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

MAX_RESPONSE_BYTES = 1_048_576


class AdsbError(RuntimeError):
    code = "adsb_error"

    def __init__(self, message: str, *, warnings: tuple[str, ...] = ()):
        self.warnings = warnings
        super().__init__(message)


class AdsbUnavailable(AdsbError):
    code = "adsb_unavailable"


class AdsbInvalidResponse(AdsbError):
    code = "adsb_invalid_response"


class LegacyDump1090ExposureNotAllowed(AdsbError):
    code = "legacy_dump1090_exposure_not_allowed"


class AdsbCleanupError(AdsbError):
    code = "adsb_cleanup_failed"

    def __init__(self, message: str, *, warnings: tuple[str, ...] = (),
                 partial_data: dict[str, object] | None = None):
        self.partial_data = partial_data
        super().__init__(message, warnings=warnings)


@dataclass(frozen=True)
class Aircraft:
    icao: str
    callsign: str | None = None
    altitude_ft: int | None = None
    speed_kt: float | None = None
    latitude: float | None = None
    longitude: float | None = None
    track_deg: float | None = None
    distance_km: float | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _number(value: object, *, minimum: float, maximum: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) and minimum <= number <= maximum else None


def _integer(value: object, *, minimum: int, maximum: int) -> int | None:
    number = _number(value, minimum=minimum, maximum=maximum)
    return int(number) if number is not None and number.is_integer() else None


def parse_aircraft(payload: object) -> list[Aircraft]:
    """Normalize the exact Antirez list payload, dropping malformed identities."""
    if not isinstance(payload, list):
        raise AdsbInvalidResponse("dump1090 data.json must contain an aircraft list.")
    aircraft: list[Aircraft] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        raw_icao = item.get("hex")
        if not isinstance(raw_icao, str):
            continue
        icao = raw_icao.strip().lower()
        if len(icao) != 6 or any(char not in "0123456789abcdef" for char in icao):
            continue
        raw_callsign = item.get("flight")
        callsign = raw_callsign.strip() if isinstance(raw_callsign, str) else ""
        lat = _number(item.get("lat"), minimum=-90, maximum=90)
        lon = _number(item.get("lon"), minimum=-180, maximum=180)
        # Antirez uses zeroes when no position has been decoded.
        if lat is None or lon is None or (lat == 0 and lon == 0):
            lat = lon = None
        aircraft.append(Aircraft(
            icao=icao,
            callsign=callsign or None,
            altitude_ft=_integer(item.get("altitude"), minimum=-2_000, maximum=100_000),
            speed_kt=_number(item.get("speed"), minimum=0, maximum=2_000),
            latitude=lat,
            longitude=lon,
            track_deg=_number(item.get("track"), minimum=0, maximum=360),
        ))
    return aircraft


def fetch_aircraft(url: str, *, timeout: float = 1.0,
                   opener: Callable[..., object] = urlopen,
                   max_bytes: int = MAX_RESPONSE_BYTES) -> list[Aircraft]:
    request = Request(url, headers={"Accept": "application/json"})
    try:
        with opener(request, timeout=timeout) as response:  # type: ignore[attr-defined]
            content_length = response.headers.get("Content-Length")
            if content_length is not None:
                try:
                    length = int(content_length)
                    if length < 0:
                        raise ValueError
                    if length > max_bytes:
                        raise AdsbInvalidResponse("dump1090 response exceeded the safety limit.")
                except ValueError as exc:
                    raise AdsbInvalidResponse("dump1090 returned an invalid Content-Length.") from exc
            raw = response.read(max_bytes + 1)
    except AdsbError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise AdsbUnavailable("dump1090 HTTP endpoint is not reachable.") from exc
    if len(raw) > max_bytes:
        raise AdsbInvalidResponse("dump1090 response exceeded the safety limit.")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AdsbInvalidResponse("dump1090 returned invalid JSON.") from exc
    return parse_aircraft(payload)


def merge_samples(samples: Iterable[Iterable[Aircraft]]) -> list[Aircraft]:
    merged: dict[str, Aircraft] = {}
    for sample in samples:
        for current in sample:
            previous = merged.get(current.icao)
            if previous is None:
                merged[current.icao] = current
                continue
            values = {
                field: getattr(current, field) if getattr(current, field) is not None
                else getattr(previous, field)
                for field in (
                    "callsign", "altitude_ft", "speed_kt", "latitude",
                    "longitude", "track_deg", "distance_km",
                )
            }
            merged[current.icao] = replace(previous, **values)
    return list(merged.values())


def add_distances(aircraft: Iterable[Aircraft], latitude: float | None,
                  longitude: float | None) -> list[Aircraft]:
    if latitude is None or longitude is None:
        return list(aircraft)
    result: list[Aircraft] = []
    for item in aircraft:
        if item.latitude is None or item.longitude is None:
            result.append(item)
            continue
        lat1, lat2 = math.radians(latitude), math.radians(item.latitude)
        dlat = lat2 - lat1
        dlon = math.radians(item.longitude - longitude)
        hav = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
        distance = 6371.0088 * 2 * math.asin(min(1.0, math.sqrt(hav)))
        result.append(replace(item, distance_km=round(distance, 3)))
    return result
