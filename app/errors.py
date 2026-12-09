"""Domain errors rendered as a stable JSON envelope.

Every error body is {"detail": str, "code": str, "details": list} so a client
can branch on code without parsing prose, and the 404 body is identical for a
missing row and a row outside the caller scope.
"""

from __future__ import annotations

from typing import Any


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []


class NotFound(ApiError):
    def __init__(self, message: str = "contract not found") -> None:
        super().__init__(404, "not_found", message)


NOT_FOUND_BODY: dict[str, Any] = {
    "detail": "contract not found",
    "code": "not_found",
    "details": [],
}
