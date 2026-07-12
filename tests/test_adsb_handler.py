from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from radio_operator.adsb import AdsbUnavailable, Aircraft
from radio_operator.config import RadioConfig, ReceiverLocation
from radio_operator.rigctl import Tuning
from radio_operator.results import error_result
from tools import adsb_snapshot


class NoTouchClient:
    def __getattr__(self, name):
        raise AssertionError(f"unexpected SDR++ access: {name}")


class Clock:
    def __init__(self): self.value = 0
    def monotonic(self): return self.value
    def sleep(self, seconds): self.value += seconds


class RestoreFailClient:
    tuning = Tuning(102_600_000, "WFM", 180_000)
    def get_tuning(self): return self.tuning
    def stop_reception(self): pass
    def tune(self, *args, **kwargs): raise RuntimeError("private restore detail")
    def start_reception(self): raise AssertionError("unreachable")


class Child:
    def poll(self): return None
    def terminate(self): pass
    def wait(self, timeout): return 0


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
    assert payload["data"]["positioned_aircraft_count"] == 1
    assert payload["data"]["closest_aircraft"]["icao"] == "abcdef"
    assert payload["data"]["aircraft"][0]["distance_km"] is not None
    assert payload["data"]["decoder_ownership"] == "user"
    assert payload["data"]["source"] == "http://127.0.0.1:8080/data.json"


def test_no_receiver_or_no_position_returns_null_closest_with_actionable_warning():
    for config, aircraft, expected in (
        (RadioConfig(), [Aircraft("abcdef", latitude=1, longitude=2)], "configure receiver"),
        (RadioConfig(receiver=ReceiverLocation(1, 2)), [Aircraft("abcdef")], "no decoded positions"),
    ):
        clock = Clock()
        payload = json.loads(adsb_snapshot(
            {"observation_seconds": 5}, config=config, client=NoTouchClient(),
            fetcher=lambda aircraft=aircraft: aircraft, sleeper=clock.sleep,
            monotonic=clock.monotonic,
            clock=lambda: datetime(2026, 7, 12, tzinfo=timezone.utc),
            observation_interval=5,
        ))
        assert payload["data"]["closest_aircraft"] is None
        assert expected in " ".join(payload["warnings"])


def test_closest_and_counts_use_returned_limited_set_deterministically():
    clock = Clock()
    aircraft = [
        Aircraft("bbbbbb", latitude=0, longitude=2),
        Aircraft("aaaaaa", latitude=0, longitude=1),
    ]
    payload = json.loads(adsb_snapshot(
        {"observation_seconds": 5, "limit": 1},
        config=RadioConfig(receiver=ReceiverLocation(0, 0)), client=NoTouchClient(),
        fetcher=lambda: aircraft, sleeper=clock.sleep, monotonic=clock.monotonic,
        clock=lambda: datetime(2026, 7, 12, tzinfo=timezone.utc), observation_interval=5,
    ))
    assert payload["data"]["aircraft_count"] == 1
    assert payload["data"]["positioned_aircraft_count"] == 1
    assert payload["data"]["closest_aircraft"]["icao"] == "bbbbbb"


def test_handler_validates_args_and_maps_expected_errors():
    invalid = json.loads(adsb_snapshot({"observation_seconds": True}, config=RadioConfig()))
    assert invalid["error"]["code"] == "invalid_arguments"
    unavailable = json.loads(adsb_snapshot(
        {}, config=RadioConfig(), client=NoTouchClient(),
        fetcher=lambda: (_ for _ in ()).throw(AdsbUnavailable("offline")),
    ))
    assert unavailable["error"]["code"] == "adsb_unavailable"


def test_handler_default_managed_launch_refusal_has_stable_code():
    payload = json.loads(adsb_snapshot(
        {}, config=RadioConfig(dump1090_path=Path("/configured/dump1090")),
        client=NoTouchClient(),
        fetcher=lambda: (_ for _ in ()).throw(AdsbUnavailable("offline")),
    ))
    assert payload["error"]["code"] == "legacy_dump1090_exposure_not_allowed"


def test_handler_sanitizes_unexpected_failures():
    payload = json.loads(adsb_snapshot(
        {}, config=RadioConfig(), client=NoTouchClient(),
        fetcher=lambda: (_ for _ in ()).throw(RuntimeError("secret /Users/name")),
    ))
    assert payload["error"]["code"] == "internal_error"
    assert "/Users/name" not in json.dumps(payload)


def test_handler_cleanup_failure_returns_sanitized_structured_partial_observation():
    clock = Clock()
    values = iter([AdsbUnavailable("offline"), [Aircraft("abcdef", altitude_ft=1234)]])
    def fetch():
        value = next(values, [Aircraft("abcdef", altitude_ft=1234)])
        if isinstance(value, Exception): raise value
        return value
    payload = json.loads(adsb_snapshot(
        {"observation_seconds": 5},
        config=RadioConfig(
            dump1090_path=Path("/configured/dump1090"),
            allow_legacy_dump1090_all_interfaces=True,
        ),
        client=RestoreFailClient(), fetcher=fetch,
        popen=lambda *args, **kwargs: Child(), sleeper=clock.sleep,
        monotonic=clock.monotonic,
        clock=lambda: datetime(2026, 7, 12, tzinfo=timezone.utc),
        observation_interval=5,
    ))
    assert payload["ok"] is False
    assert payload["error"]["code"] == "adsb_cleanup_failed"
    assert payload["data"]["aircraft_count"] == 1
    assert payload["data"]["aircraft"][0]["altitude_ft"] == 1234
    assert "private restore detail" not in json.dumps(payload)


def test_error_result_shape_is_unchanged_without_partial_data():
    assert set(json.loads(error_result("x", "y"))) == {"ok", "error", "warnings"}
