from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from radio_operator.adsb import (
    AdsbCleanupError, AdsbUnavailable, Aircraft,
    LegacyDump1090ExposureNotAllowed,
)
from radio_operator.orchestrator import take_adsb_snapshot
from radio_operator.rigctl import Tuning
from radio_operator.state import OperationBusyError, OperationCoordinator


class Clock:
    def __init__(self):
        self.value = 0.0

    def monotonic(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds


class Client:
    def __init__(self, fail_restore=False):
        self.saved = Tuning(102_600_000, "WFM", 180_000)
        self.calls = []
        self.fail_restore = fail_restore

    def get_tuning(self):
        self.calls.append("get")
        return self.saved

    def stop_reception(self):
        self.calls.append("stop")

    def tune(self, tuning, start_reception=False):
        self.calls.append(("tune", tuning, start_reception))
        if self.fail_restore:
            raise RuntimeError("private detail")
        return tuning

    def start_reception(self):
        self.calls.append("start")


class Child:
    def __init__(self, *, polls=None, wait_timeouts=0, terminate_error=False, kill_error=False):
        self.polls = list(polls or [None])
        self.wait_timeouts = wait_timeouts
        self.terminated = False
        self.killed = False
        self.terminate_error = terminate_error
        self.kill_error = kill_error

    def poll(self):
        return self.polls.pop(0) if len(self.polls) > 1 else self.polls[0]

    def terminate(self):
        self.terminated = True
        if self.terminate_error:
            raise OSError("cannot terminate")

    def kill(self):
        self.killed = True
        if self.kill_error:
            raise OSError("cannot kill")

    def wait(self, timeout):
        if self.wait_timeouts:
            self.wait_timeouts -= 1
            import subprocess
            raise subprocess.TimeoutExpired("dump1090", timeout)
        return 0


def kwargs(clock, client=None):
    return dict(
        client=client or Client(), dump1090_path=Path("/configured/dump1090"),
        http_url="http://127.0.0.1:8080/data.json", receiver_latitude=None,
        receiver_longitude=None, observation_seconds=5, limit=20,
        restore_sdrpp=True, sleeper=clock.sleep, monotonic=clock.monotonic,
        allow_legacy_dump1090_all_interfaces=True,
        clock=lambda: datetime(2026, 7, 12, tzinfo=timezone.utc),
        startup_timeout=1, poll_interval=.25, observation_interval=1,
    )


def test_user_owned_http_is_queried_but_never_disturbed():
    clock, client = Clock(), Client()
    called = []
    result = take_adsb_snapshot(**kwargs(clock, client),
        fetcher=lambda: [Aircraft("abcdef")], popen=lambda *a, **k: called.append((a, k)))
    assert result.decoder_ownership == "user"
    assert len(result.aircraft) == 1
    assert called == [] and client.calls == []
    assert "security.user_owned_decoder_binding_not_verified" in result.warnings
    assert any("configure receiver" in warning for warning in result.warnings)


def test_managed_launch_default_refuses_exposure_before_any_mutation_or_spawn():
    clock, client, launched = Clock(), Client(), []
    with pytest.raises(LegacyDump1090ExposureNotAllowed) as caught:
        take_adsb_snapshot(
            **{**kwargs(clock, client), "allow_legacy_dump1090_all_interfaces": False},
            fetcher=lambda: (_ for _ in ()).throw(AdsbUnavailable("offline")),
            popen=lambda *args, **kw: launched.append((args, kw)),
        )
    assert getattr(caught.value, "code", None) == "legacy_dump1090_exposure_not_allowed"
    assert client.calls == []
    assert launched == []


def test_managed_child_exact_argv_cleanup_and_restoration():
    clock, client, child, launch = Clock(), Client(), Child(), []
    attempts = iter([AdsbUnavailable("no"), AdsbUnavailable("warming"), [Aircraft("abcdef")]])

    def fetch():
        value = next(attempts, [Aircraft("abcdef", altitude_ft=2000)])
        if isinstance(value, Exception):
            raise value
        return value

    def popen(*args, **kw):
        launch.append((args, kw))
        return child

    result = take_adsb_snapshot(**kwargs(clock, client), fetcher=fetch, popen=popen)
    assert launch[0][0][0] == [
        "/configured/dump1090", "--interactive", "--net",
        "--net-http-port", "8080",
    ]
    assert launch[0][1]["shell"] is False
    assert child.terminated and not child.killed
    assert client.calls == ["get", "stop", ("tune", client.saved, False), "start"]
    assert result.decoder_ownership == "plugin" and result.restored_tuning == client.saved
    assert "security.legacy_dump1090_binds_all_interfaces" in result.warnings


def test_early_exit_and_readiness_timeout_cleanup_child_and_restore():
    for child in (Child(polls=[1]), Child()):
        clock, client = Clock(), Client()
        with pytest.raises(AdsbUnavailable):
            take_adsb_snapshot(**kwargs(clock, client),
                fetcher=lambda: (_ for _ in ()).throw(AdsbUnavailable("no")),
                popen=lambda *a, _child=child, **k: _child)
        assert client.calls[-2:] == [("tune", client.saved, False), "start"]
        if child.polls[0] is None:
            assert child.terminated


def test_terminate_timeout_uses_kill_and_reports_warning():
    clock, child = Clock(), Child(wait_timeouts=1)
    values = iter([AdsbUnavailable("no"), [Aircraft("abcdef")]])
    def fetch():
        value = next(values, [Aircraft("abcdef")])
        if isinstance(value, Exception): raise value
        return value
    result = take_adsb_snapshot(**kwargs(clock), fetcher=fetch,
                                popen=lambda *a, **k: child)
    assert child.terminated and child.killed
    assert "cleanup.dump1090_terminate_timed_out" in result.warnings
    assert "security.legacy_dump1090_binds_all_interfaces" in result.warnings
    assert any("configure receiver" in warning for warning in result.warnings)


def test_terminate_error_uses_exact_child_kill_and_kill_error_is_cleanup_failure():
    for child, error_expected in (
        (Child(terminate_error=True), False),
        (Child(terminate_error=True, kill_error=True), True),
    ):
        clock = Clock()
        values = iter([AdsbUnavailable("no"), [Aircraft("abcdef")]])
        def fetch():
            value = next(values, [Aircraft("abcdef")])
            if isinstance(value, Exception): raise value
            return value
        if error_expected:
            with pytest.raises(AdsbCleanupError):
                take_adsb_snapshot(**kwargs(clock), fetcher=fetch,
                                   popen=lambda *a, **k: child)
        else:
            result = take_adsb_snapshot(**kwargs(clock), fetcher=fetch,
                                        popen=lambda *a, **k: child)
            assert "cleanup.dump1090_terminate_failed" in result.warnings
            assert "security.legacy_dump1090_binds_all_interfaces" in result.warnings
            assert any("configure receiver" in warning for warning in result.warnings)
        assert child.terminated and child.killed


def test_partial_observation_cannot_hide_restore_failure():
    clock, client = Clock(), Client(fail_restore=True)
    values = iter([AdsbUnavailable("no"), [Aircraft("abcdef")]])
    def fetch():
        value = next(values, [Aircraft("abcdef")])
        if isinstance(value, Exception): raise value
        return value
    with pytest.raises(AdsbCleanupError) as caught:
        take_adsb_snapshot(**kwargs(clock, client), fetcher=fetch,
                           popen=lambda *a, **k: Child())
    assert "cleanup.sdrpp_restore_failed" in caught.value.warnings
    assert "adsb.partial_aircraft_count=1" in caught.value.warnings
    assert "security.legacy_dump1090_binds_all_interfaces" in caught.value.warnings
    assert caught.value.partial_data["aircraft_count"] == 1
    assert caught.value.partial_data["aircraft"][0]["icao"] == "abcdef"


def test_simultaneous_child_cleanup_and_restore_failures_are_aggregated_with_partial_data():
    clock, client = Clock(), Client(fail_restore=True)
    child = Child(terminate_error=True, kill_error=True)
    values = iter([AdsbUnavailable("no"), [Aircraft("abcdef", latitude=1, longitude=2)]])
    def fetch():
        value = next(values, [Aircraft("abcdef", latitude=1, longitude=2)])
        if isinstance(value, Exception): raise value
        return value
    with pytest.raises(AdsbCleanupError) as caught:
        take_adsb_snapshot(**kwargs(clock, client), fetcher=fetch,
                           popen=lambda *a, **k: child)
    assert "cleanup.dump1090_failed" in caught.value.warnings
    assert "cleanup.sdrpp_restore_failed" in caught.value.warnings
    assert "cleanup.dump1090_kill_failed" in caught.value.warnings
    assert "security.legacy_dump1090_binds_all_interfaces" in caught.value.warnings
    assert caught.value.partial_data["aircraft_count"] == 1
    assert caught.value.partial_data["positioned_aircraft_count"] == 1
    assert len(caught.value.warnings) == len(set(caught.value.warnings))


def test_readiness_and_child_cleanup_failure_preserve_security_without_partial_data():
    clock, client = Clock(), Client()
    child = Child(terminate_error=True, kill_error=True)
    with pytest.raises(AdsbCleanupError) as caught:
        take_adsb_snapshot(
            **kwargs(clock, client),
            fetcher=lambda: (_ for _ in ()).throw(AdsbUnavailable("offline")),
            popen=lambda *a, **k: child,
        )
    assert caught.value.partial_data is None
    assert caught.value.warnings[0] == "security.legacy_dump1090_binds_all_interfaces"
    assert "cleanup.dump1090_kill_failed" in caught.value.warnings
    assert "cleanup.dump1090_failed" in caught.value.warnings
    assert "adsb.primary_operation_failed" in caught.value.warnings


def test_restore_failure_before_result_preserves_managed_security_warning():
    class StopAndRestoreFailClient(Client):
        def stop_reception(self):
            self.calls.append("stop")
            raise RuntimeError("stop failed")
        def tune(self, tuning, start_reception=False):
            self.calls.append(("tune", tuning, start_reception))
            raise RuntimeError("restore failed")
    clock, client = Clock(), StopAndRestoreFailClient()
    with pytest.raises(AdsbCleanupError) as caught:
        take_adsb_snapshot(
            **kwargs(clock, client),
            fetcher=lambda: (_ for _ in ()).throw(AdsbUnavailable("offline")),
        )
    assert caught.value.partial_data is None
    assert caught.value.warnings[0] == "security.legacy_dump1090_binds_all_interfaces"
    assert "cleanup.sdrpp_restore_failed" in caught.value.warnings
    assert "adsb.primary_operation_failed" in caught.value.warnings


def test_observation_error_and_cancellation_always_cleanup_and_restore():
    for failure in (AdsbUnavailable("dropped"), KeyboardInterrupt()):
        clock, client, child = Clock(), Client(), Child()
        calls = 0
        def fetch():
            nonlocal calls
            calls += 1
            if calls == 1:
                raise AdsbUnavailable("not started")
            if calls == 2:
                return [Aircraft("abcdef")]
            raise failure
        with pytest.raises(type(failure)):
            take_adsb_snapshot(**kwargs(clock, client), fetcher=fetch,
                               popen=lambda *a, **k: child)
        assert child.terminated
        assert client.calls[-2:] == [("tune", client.saved, False), "start"]


def test_managed_security_warning_survives_post_readiness_adsb_error():
    clock, client, child = Clock(), Client(), Child()
    calls = 0
    def fetch():
        nonlocal calls
        calls += 1
        if calls == 1: raise AdsbUnavailable("not started")
        if calls == 2: return [Aircraft("abcdef")]
        raise AdsbUnavailable("dropped")
    with pytest.raises(AdsbUnavailable) as caught:
        take_adsb_snapshot(**kwargs(clock, client), fetcher=fetch,
                           popen=lambda *a, **k: child)
    assert "security.legacy_dump1090_binds_all_interfaces" in caught.value.warnings


def test_spawn_failure_restores_without_attempting_child_cleanup():
    clock, client = Clock(), Client()
    def fail_spawn(*args, **kwargs):
        raise OSError("launch failed")
    with pytest.raises(OSError):
        take_adsb_snapshot(**kwargs(clock, client),
            fetcher=lambda: (_ for _ in ()).throw(AdsbUnavailable("no")),
            popen=fail_spawn)
    assert client.calls == ["get", "stop", ("tune", client.saved, False), "start"]


def test_shared_coordinator_rejects_recording_contention():
    coordinator = OperationCoordinator()
    clock = Clock()
    with coordinator.acquire("recording"):
        with pytest.raises(OperationBusyError) as caught:
            take_adsb_snapshot(**kwargs(clock), coordinator=coordinator,
                               fetcher=lambda: [])
    assert caught.value.owner == "recording"


def test_limit_applies_after_merge():
    clock = Clock()
    result = take_adsb_snapshot(**{**kwargs(clock), "limit": 1},
        fetcher=lambda: [Aircraft("abcdef"), Aircraft("123456")])
    assert len(result.aircraft) == 1


def test_custom_http_port_is_passed_exactly_and_ipv6_managed_launch_fails_closed():
    clock, client, launch = Clock(), Client(), []
    values = iter([AdsbUnavailable("no"), [Aircraft("abcdef")]])
    def fetch():
        value = next(values, [Aircraft("abcdef")])
        if isinstance(value, Exception): raise value
        return value
    take_adsb_snapshot(**{**kwargs(clock, client),
        "http_url": "http://127.0.0.1:18080/data.json"}, fetcher=fetch,
        popen=lambda *args, **kw: launch.append((args, kw)) or Child())
    assert launch[0][0][0][-2:] == ["--net-http-port", "18080"]

    clock, client = Clock(), Client()
    with pytest.raises(AdsbUnavailable, match="IPv4"):
        take_adsb_snapshot(**{**kwargs(clock, client),
            "http_url": "http://[::1]:8080/data.json"},
            fetcher=lambda: (_ for _ in ()).throw(AdsbUnavailable("no")))


def test_managed_launch_requires_exact_data_json_path():
    clock = Clock()
    with pytest.raises(AdsbUnavailable, match="/data.json"):
        take_adsb_snapshot(**{**kwargs(clock),
            "http_url": "http://127.0.0.1:8080/aircraft.json"},
            fetcher=lambda: (_ for _ in ()).throw(AdsbUnavailable("no")))
