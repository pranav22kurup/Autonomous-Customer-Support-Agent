from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TokenRequest(BaseModel):
    role: str = "reviewer"
    customer_id: str | None = None
    email: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    customer_id: str | None = None
    display_name: str
    expires_at: datetime


class ErrorResponse(BaseModel):
    error_code: str
    message: str
    details: dict[str, Any] = {}
