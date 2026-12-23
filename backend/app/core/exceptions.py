from typing import Any


class AppError(Exception):
    """Base domain error."""

    status_code: int = 400
    error_code: str = "APP_ERROR"

    def __init__(self, message: str, *, code: str | None = None, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.error_code = code
        self.details = details or {}


class NotFoundError(AppError):
    status_code = 404
    error_code = "NOT_FOUND"


class AuthorizationError(AppError):
    status_code = 403
    error_code = "FORBIDDEN"


class AuthenticationError(AppError):
    status_code = 401
    error_code = "UNAUTHORIZED"


class ConflictError(AppError):
    status_code = 409
    error_code = "CONFLICT"


class ValidationError(AppError):
    status_code = 422
    error_code = "VALIDATION_ERROR"


class PolicyViolationError(AppError):
    status_code = 422
    error_code = "POLICY_VIOLATION"
