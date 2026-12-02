"""领域动作的业务拒绝：HTTP 仍返回 200 与统一 ActionResult，
但 ``ok=False``，并可携带拒绝时的最新条目（例如归档拦截时的核验台账）。"""
from __future__ import annotations

from typing import Any


class ActionRejected(Exception):
    def __init__(self, message: str, entry: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.entry = entry
