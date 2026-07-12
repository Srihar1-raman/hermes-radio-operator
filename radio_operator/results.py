"""Stable JSON result envelopes shared by every tool."""

from __future__ import annotations

import json
from typing import Any


def success_result(data: dict[str, Any], warnings: list[str] | None = None) -> str:
    return json.dumps(
        {"ok": True, "data": data, "warnings": list(warnings or [])},
        separators=(",", ":"),
        sort_keys=True,
    )


def error_result(
    code: str,
    message: str,
    warnings: list[str] | None = None,
    data: dict[str, Any] | None = None,
) -> str:
    envelope: dict[str, Any] = {
            "ok": False,
            "error": {"code": code, "message": message},
            "warnings": list(warnings or []),
    }
    # Preserve the frozen error-envelope shape unless a caller has verified
    # structured partial results worth returning alongside a cleanup failure.
    if data is not None:
        envelope["data"] = data
    return json.dumps(envelope, separators=(",", ":"), sort_keys=True)
