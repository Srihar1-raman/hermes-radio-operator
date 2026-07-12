from __future__ import annotations

import pytest

from radio_operator.state import OperationBusyError, OperationCoordinator


def test_competing_operation_is_rejected_without_waiting():
    coordinator = OperationCoordinator()
    with coordinator.acquire("recording"):
        assert coordinator.owner == "recording"
        with pytest.raises(OperationBusyError) as caught:
            with coordinator.acquire("adsb"):
                pass
        assert caught.value.code == "radio_busy"
        assert caught.value.owner == "recording"
    assert coordinator.owner is None


def test_owner_released_when_operation_raises():
    coordinator = OperationCoordinator()
    with pytest.raises(RuntimeError):
        with coordinator.acquire("adsb"):
            raise RuntimeError("simulated failure")
    assert coordinator.owner is None
    with coordinator.acquire("recording"):
        assert coordinator.owner == "recording"


def test_unknown_owner_is_rejected():
    coordinator = OperationCoordinator()
    with pytest.raises(ValueError, match="recording.*adsb"):
        with coordinator.acquire("other"):  # type: ignore[arg-type]
            pass
