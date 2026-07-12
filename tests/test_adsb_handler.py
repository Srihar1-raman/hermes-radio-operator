from __future__ import annotations

import json
from datetime import datetime, timezone

from radio_operator.adsb import AdsbUnavailable, Aircraft
from radio_operator.config import RadioConfig, ReceiverLocation
from radio_operator.rigctl import Tuning
from tools import adsb_snapshot


class NoTouchClient:
    def __getattr__(self, name):
        raise AssertionError(f"unexpected SDR++ access: {name}")


class Clock:
    def __init__(self): self.value = 0
    def monotonic(self): return self.value
    def sleep(self, seconds): self.value += seconds


def test_handler_defaults_and_normalized_json_envelope():
    clock = Clock()
    payload = json.loads(adsb_snapshot(
        {}, config=RadioConfig(receiver=ReceiverLocation(0, 0)),
        client=NoTouchClient(), fetcher=lambda: [Aircraft("abcdef", latitude=0, longitude=1)],
        sleeper=clock.sleep, monotonic=clock.monotonic,
        clock=lambda: datetime(2026, 7, 12, tzinfo=timezone.utc),
        observation_interval=20,
    ))
    assert payload["ok"] is True
    assert payload["data"]["aircraft_count"] == 1
    assert payload["data"]["aircraft"][0]["distance_km"] is not None
    assert payload["data"]["decoder_ownership"] == "user"
    assert payload["data"]["source"] == "http://127.0.0.1:8080/data.json"


def test_handler_validates_args_and_maps_expected_errors():
    invalid = json.loads(adsb_snapshot({"observation_seconds": True}, config=RadioConfig()))
    assert invalid["error"]["code"] == "invalid_arguments"
    unavailable = json.loads(adsb_snapshot(
        {}, config=RadioConfig(), client=NoTouchClient(),
        fetcher=lambda: (_ for _ in ()).throw(AdsbUnavailable("offline")),
    ))
    assert unavailable["error"]["code"] == "adsb_unavailable"


def test_handler_sanitizes_unexpected_failures():
    payload = json.loads(adsb_snapshot(
        {}, config=RadioConfig(), client=NoTouchClient(),
        fetcher=lambda: (_ for _ in ()).throw(RuntimeError("secret /Users/name")),
    ))
    assert payload["error"]["code"] == "internal_error"
    assert "/Users/name" not in json.dumps(payload)
