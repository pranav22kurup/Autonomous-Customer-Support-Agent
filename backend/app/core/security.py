from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

import jwt

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError

Role = Literal["customer", "reviewer", "admin"]


@dataclass(frozen=True)
class Principal:
    """Immutable authenticated identity."""

    subject: str
    role: Role
    customer_id: str | None = None
    display_name: str = ""

    @property
    def is_reviewer(self) -> bool:
        return self.role in ("reviewer", "admin")

    @property
    def is_customer(self) -> bool:
        return self.role == "customer"


def create_access_token(
    *,
    subject: str,
    role: Role,
    customer_id: str | None = None,
    display_name: str = "",
    expires_minutes: int | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=expires_minutes or settings.jwt_exp_minutes)
    payload = {
        "sub": subject,
        "role": role,
        "customer_id": customer_id,
        "name": display_name,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> Principal:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid or expired authentication token") from exc

    role = payload.get("role")
    sub = payload.get("sub")
    if role not in ("customer", "reviewer", "admin") or not sub:
        raise AuthenticationError("Malformed authentication token claims")

    customer_id = payload.get("customer_id")
    if role == "customer" and not customer_id:
        raise AuthenticationError("Customer token is missing customer_id claim")

    return Principal(
        subject=str(sub),
        role=role,
        customer_id=str(customer_id) if customer_id else None,
        display_name=str(payload.get("name") or sub),
    )
