from __future__ import annotations

import json
from pathlib import Path

import pytest

import tools
from radio_operator.config import RadioConfig
from radio_operator.recording import (
    RecordingCleanupError,
    RecordingUnverified,
    record_audio,
)
from radio_operator.rigctl import RigctlProtocolError, Tuning
from radio_operator.state import OperationBusyError, OperationCoordinator


SAVED = Tuning(102_600_000, "WFM", 180_000)
REQUESTED = Tuning(124_550_000, "AM", 10_000)


class FakeClient:
    def __init__(self, root: Path, *, on_stop=None, fail_start=False, fail_stop=False, fail_restore=False):
        self.root = root
        self.on_stop = on_stop
        self.fail_start = fail_start
        self.fail_stop = fail_stop
        self.fail_restore = fail_restore
        self.commands = []
        self.tunes = []

    def get_tuning(self):
        return SAVED

    def tune(self, tuning, *, start_reception=True):
        self.tunes.append((tuning, start_reception))
        if self.fail_restore and tuning == SAVED:
            raise RigctlProtocolError("restore failed")
        return tuning

    def start_recording(self):
        command = r"\recorder_start"
        self.commands.append(command)
        if self.fail_start:
            raise RigctlProtocolError("start failed")

    def stop_recording(self):
        command = r"\recorder_stop"
        self.commands.append(command)
        if self.on_stop:
            self.on_stop(self.root)
        if self.fail_stop:
            raise RigctlProtocolError("stop failed")


def no_wait(_seconds):
    return None


def record(root, client=None, **kwargs):
    return record_audio(
        client=client or FakeClient(root, on_stop=lambda p: (p / "new.wav").write_bytes(b"wav")),
        recordings_dir=root,
        duration_seconds=5,
        sleeper=no_wait,
        monotonic=lambda: 0.0,
        settle_seconds=0,
        **kwargs,
    )


def test_success_proves_file_and_restores_saved_tuning(tmp_path):
    client = FakeClient(tmp_path, on_stop=lambda p: (p / "clip.wav").write_bytes(b"content"))
    result = record(tmp_path, client, requested_tuning=REQUESTED)
    assert result.path == (tmp_path / "clip.wav").resolve()
    assert result.size_bytes == 7
    assert result.duration_seconds == 5
    assert result.recorded_tuning == REQUESTED
    assert result.restored_tuning == SAVED
    assert client.commands == [r"\recorder_start", r"\recorder_stop"]
    assert client.tunes == [(REQUESTED, True), (SAVED, False)]


@pytest.mark.parametrize(
    "writer",
    [
        None,
        lambda p: (p / "empty.wav").touch(),
        lambda p: (p / "wrong.mp3").write_bytes(b"data"),
        lambda p: ((p / "one.wav").write_bytes(b"1"), (p / "two.wav").write_bytes(b"2")),
    ],
    ids=["no-file", "empty", "wrong-extension", "multiple"],
)
def test_unverified_outputs_are_rejected_and_restored(tmp_path, writer):
    client = FakeClient(tmp_path, on_stop=writer)
    with pytest.raises(RecordingUnverified):
        record(tmp_path, client)
    assert client.commands[-1] == r"\recorder_stop"
    assert client.tunes == [(SAVED, False)]


def test_modified_preexisting_file_is_not_attributed_to_recording(tmp_path):
    existing = tmp_path / "old.wav"
    existing.write_bytes(b"old")
    client = FakeClient(tmp_path, on_stop=lambda _p: existing.write_bytes(b"changed"))
    with pytest.raises(RecordingUnverified):
        record(tmp_path, client)


def test_symlink_escape_is_rejected(tmp_path):
    outside = tmp_path.parent / "outside-recording.wav"
    outside.write_bytes(b"outside")
    client = FakeClient(tmp_path, on_stop=lambda p: (p / "escape.wav").symlink_to(outside))
    try:
        with pytest.raises(RecordingUnverified):
            record(tmp_path, client)
    finally:
        outside.unlink()


def test_start_failure_still_stops_and_restores(tmp_path):
    client = FakeClient(tmp_path, fail_start=True)
    with pytest.raises(RigctlProtocolError):
        record(tmp_path, client)
    assert client.commands == [r"\recorder_start", r"\recorder_stop"]
    assert client.tunes == [(SAVED, False)]


def test_wait_exception_still_stops_and_restores(tmp_path):
    client = FakeClient(tmp_path)

    def explode(_seconds):
        raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError, match="cancelled"):
        record_audio(
            client=client,
            recordings_dir=tmp_path,
            duration_seconds=5,
            sleeper=explode,
            monotonic=lambda: 0.0,
            settle_seconds=0,
        )
    assert client.commands[-1] == r"\recorder_stop"
    assert client.tunes == [(SAVED, False)]


def test_stop_failure_is_reported_even_when_file_exists(tmp_path):
    client = FakeClient(
        tmp_path,
        on_stop=lambda p: (p / "clip.wav").write_bytes(b"ok"),
        fail_stop=True,
    )
    with pytest.raises(RecordingCleanupError) as captured:
        record(tmp_path, client)
    assert captured.value.warnings == (
        "cleanup.recorder_stop_failed",
        "recording.file_verified name='clip.wav' size_bytes=2",
    )
    assert client.tunes == [(SAVED, False)]


def test_restore_failure_is_separate_and_mentions_verified_file(tmp_path):
    client = FakeClient(
        tmp_path,
        on_stop=lambda p: (p / "clip.wav").write_bytes(b"ok"),
        fail_restore=True,
    )
    with pytest.raises(RecordingCleanupError) as captured:
        record(tmp_path, client)
    assert str(captured.value) == "Recording cleanup was incomplete."
    assert captured.value.warnings == (
        "cleanup.tuning_restore_failed",
        "recording.file_verified name='clip.wav' size_bytes=2",
    )


def test_simultaneous_stop_and_restore_failures_are_both_reported(tmp_path):
    client = FakeClient(
        tmp_path,
        on_stop=lambda p: (p / "clip.wav").write_bytes(b"ok"),
        fail_stop=True,
        fail_restore=True,
    )
    with pytest.raises(RecordingCleanupError) as captured:
        record(tmp_path, client)
    assert captured.value.warnings == (
        "cleanup.recorder_stop_failed",
        "cleanup.tuning_restore_failed",
        "recording.file_verified name='clip.wav' size_bytes=2",
    )


def test_primary_failure_with_both_cleanup_failures_is_sanitized(tmp_path):
    client = FakeClient(tmp_path, fail_start=True, fail_stop=True, fail_restore=True)
    with pytest.raises(RecordingCleanupError) as captured:
        record(tmp_path, client)
    assert captured.value.warnings == (
        "cleanup.recorder_stop_failed",
        "cleanup.tuning_restore_failed",
        "recording.primary_operation_failed",
    )
    assert "start failed" not in str(captured.value)


def test_tool_cleanup_error_contains_both_sanitized_facts(tmp_path):
    client = FakeClient(tmp_path, fail_start=True, fail_stop=True, fail_restore=True)
    payload = json.loads(tools.radio_record(
        {"duration_seconds": 5},
        config=RadioConfig(recordings_dir=tmp_path),
        client=client,
        sleeper=no_wait,
        monotonic=lambda: 0.0,
        settle_seconds=0,
    ))
    assert payload["ok"] is False
    assert payload["error"] == {
        "code": "recording_cleanup_failed",
        "message": "Recording cleanup was incomplete.",
    }
    assert payload["warnings"] == [
        "cleanup.recorder_stop_failed",
        "cleanup.tuning_restore_failed",
        "recording.primary_operation_failed",
    ]


def test_restore_can_be_disabled(tmp_path):
    client = FakeClient(tmp_path, on_stop=lambda p: (p / "clip.wav").write_bytes(b"ok"))
    result = record(tmp_path, client, restore_tuning=False)
    assert result.restored_tuning is None
    assert client.tunes == []


def test_coordinator_rejects_recording_and_adsb_contention(tmp_path):
    coordinator = OperationCoordinator()
    with coordinator.acquire("adsb"):
        with pytest.raises(OperationBusyError) as captured:
            record(tmp_path, coordinator=coordinator)
    assert captured.value.code == "radio_busy"
    assert captured.value.owner == "adsb"
    assert coordinator.owner is None


def test_coordinator_is_released_after_recording_failure(tmp_path):
    coordinator = OperationCoordinator()
    client = FakeClient(tmp_path, fail_start=True)
    with pytest.raises(RigctlProtocolError):
        record(tmp_path, client, coordinator=coordinator)
    assert coordinator.owner is None
    with coordinator.acquire("adsb"):
        assert coordinator.owner == "adsb"


@pytest.mark.parametrize("duration", [True, 0, 61, 1.5, "5"])
def test_duration_validation(duration, tmp_path):
    with pytest.raises(ValueError):
        record_audio(
            client=FakeClient(tmp_path),
            recordings_dir=tmp_path,
            duration_seconds=duration,
            sleeper=no_wait,
        )


def test_tool_success_contract(tmp_path):
    client = FakeClient(tmp_path, on_stop=lambda p: (p / "clip.wav").write_bytes(b"ok"))
    payload = json.loads(tools.radio_record(
        {
            "duration_seconds": 5,
            "frequency_hz": REQUESTED.frequency_hz,
            "mode": REQUESTED.mode,
            "bandwidth_hz": REQUESTED.bandwidth_hz,
        },
        config=RadioConfig(recordings_dir=tmp_path),
        client=client,
        sleeper=no_wait,
        monotonic=lambda: 0.0,
        settle_seconds=0,
    ))
    assert payload["ok"] is True
    assert payload["data"]["verified"] is True
    assert payload["data"]["path"] == str((tmp_path / "clip.wav").resolve())
    assert payload["data"]["recorded_tuning"] == {
        "frequency_hz": REQUESTED.frequency_hz,
        "mode": "AM",
        "bandwidth_hz": REQUESTED.bandwidth_hz,
    }
    assert payload["data"]["restored_tuning"]["frequency_hz"] == SAVED.frequency_hz


def test_tool_validates_tuple_and_configuration(tmp_path):
    partial = json.loads(tools.radio_record({"duration_seconds": 5, "mode": "AM"}))
    assert partial["error"]["code"] == "invalid_tune_tuple"

    unconfigured = json.loads(tools.radio_record(
        {"duration_seconds": 5},
        config=RadioConfig(),
        client=FakeClient(tmp_path),
        sleeper=no_wait,
    ))
    assert unconfigured["error"]["code"] == "recording_not_configured"


def test_removed_recordings_directory_is_a_stable_configuration_error(tmp_path):
    removed = tmp_path / "removed"
    removed.mkdir()
    removed.rmdir()
    payload = json.loads(tools.radio_record(
        {"duration_seconds": 5},
        config=RadioConfig(recordings_dir=removed),
        client=FakeClient(tmp_path),
        sleeper=no_wait,
    ))
    assert payload["error"] == {
        "code": "recording_not_configured",
        "message": "recordings_dir does not exist or cannot be accessed.",
    }
