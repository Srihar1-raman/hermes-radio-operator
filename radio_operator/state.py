"""Shared, non-blocking ownership for exclusive tuner operations."""

from __future__ import annotations

from contextlib import contextmanager
from threading import Lock
from typing import Iterator, Literal

OperationOwner = Literal["recording", "adsb"]


class OperationBusyError(RuntimeError):
    """Raised when another operation already owns the tuner coordinator."""

    code = "radio_busy"

    def __init__(self, owner: OperationOwner):
        self.owner = owner
        super().__init__(f"Radio hardware is busy with the '{owner}' operation.")


class OperationCoordinator:
    """Serialize recording and ADS-B without waiting or containing radio logic."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._owner: OperationOwner | None = None

    @property
    def owner(self) -> OperationOwner | None:
        with self._lock:
            return self._owner

    @contextmanager
    def acquire(self, owner: OperationOwner) -> Iterator[None]:
        if owner not in ("recording", "adsb"):
            raise ValueError("owner must be 'recording' or 'adsb'")
        with self._lock:
            if self._owner is not None:
                raise OperationBusyError(self._owner)
            self._owner = owner
        try:
            yield
        finally:
            with self._lock:
                self._owner = None


operation_coordinator = OperationCoordinator()
