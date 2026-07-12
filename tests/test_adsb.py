from __future__ import annotations

import io
import json

import pytest

from radio_operator.adsb import (
    AdsbInvalidResponse, Aircraft, add_distances, fetch_aircraft, merge_samples,
    parse_aircraft,
)


class Response:
    def __init__(self, body: bytes, headers=None):
        self.body = body
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self, amount):
        return self.body[:amount]


def test_exact_antirez_payload_normalizes_unknowns_and_zero_position():
    result = parse_aircraft([
        {"hex": " 4BB194 ", "flight": " THY12 ", "lat": 28.5, "lon": 77.1,
         "altitude": 36000, "track": 292, "speed": 511},
        {"hex": "80148d", "flight": "   ", "lat": 0, "lon": 0,
         "altitude": "9975", "speed": True},
        {"hex": "bad"}, None,
    ])
    assert result == [
        Aircraft("4bb194", "THY12", 36000, 511.0, 28.5, 77.1, 292.0),
        Aircraft("80148d", None, None, None, None, None, None),
    ]


def test_invalid_numeric_ranges_and_partial_position_are_unknown():
    item = parse_aircraft([{"hex": "abcdef", "lat": 91, "lon": 10,
                            "altitude": 200000, "speed": -1, "track": 361}])[0]
    assert item.latitude is None and item.longitude is None
    assert item.altitude_ft is None and item.speed_kt is None and item.track_deg is None


@pytest.mark.parametrize("payload", [{}, "aircraft", None])
def test_root_must_be_list(payload):
    with pytest.raises(AdsbInvalidResponse):
        parse_aircraft(payload)


def test_fetch_rejects_invalid_json_and_oversized_content():
    with pytest.raises(AdsbInvalidResponse):
        fetch_aircraft("http://127.0.0.1/data.json", opener=lambda *a, **k: Response(b"{"))
    with pytest.raises(AdsbInvalidResponse):
        fetch_aircraft("http://127.0.0.1/data.json", max_bytes=5,
                       opener=lambda *a, **k: Response(b"[]", {"Content-Length": "6"}))
    with pytest.raises(AdsbInvalidResponse):
        fetch_aircraft("http://127.0.0.1/data.json", max_bytes=5,
                       opener=lambda *a, **k: Response(b"[12345]"))


def test_merge_keeps_latest_non_null_values_and_distance_is_optional():
    merged = merge_samples([
        [Aircraft("abcdef", "OLD", 1000, latitude=1, longitude=2)],
        [Aircraft("abcdef", None, 2000, speed_kt=120)],
    ])
    assert merged == [Aircraft("abcdef", "OLD", 2000, 120, 1, 2)]
    assert add_distances(merged, None, None)[0].distance_km is None
    nearby = add_distances([Aircraft("abcdef", latitude=0, longitude=1)], 0, 0)[0]
    assert 111 < nearby.distance_km < 112
