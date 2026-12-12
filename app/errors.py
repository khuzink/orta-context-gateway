"""Domain errors rendered as one JSON shape."""

from __future__ import annotations


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None, headers: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}
        self.headers = headers or {}


class SimulatedFailure(AppError):
    def __init__(self):
        super().__init__(500, "simulated_failure", "Симулированный сбой: транзакция откатана")


class AlreadyRevokedOrMissing(Exception):
    """Sentinel raised inside the revoke transaction so the caller can classify 404 vs 409."""
