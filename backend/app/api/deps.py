from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.security import Principal, decode_access_token
from app.database.session import get_db
from app.models.customer import Customer


def get_current_principal(
    authorization: str | None = Header(default=None),
    x_customer_id: str | None = Header(default=None),
    x_role: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Principal:
    """
    Resolve authenticated identity from Bearer JWT token.
    In development mode (ALLOW_DEV_AUTH_HEADERS=true), explicit X-Role / X-Customer-Id
    headers are also accepted for automated/local CLI testing.
    """
    if authorization:
        parts = authorization.strip().split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise AuthenticationError("Invalid Authorization header format. Expected 'Bearer <token>'.")
        return decode_access_token(parts[1].strip())

    settings = get_settings()
    if settings.allow_dev_auth_headers:
        if x_role and x_role.lower() in ("reviewer", "admin"):
            return Principal(
                subject=f"dev-{x_role.lower()}",
                role="reviewer" if x_role.lower() == "reviewer" else "admin",
                display_name="Dev Reviewer",
            )
        if x_customer_id:
            cust = db.get(Customer, x_customer_id.strip())
            if cust is not None:
                return Principal(
                    subject=f"customer:{cust.id}",
                    role="customer",
                    customer_id=cust.id,
                    display_name=cust.name,
                )
            return Principal(
                subject=f"customer:{x_customer_id.strip()}",
                role="customer",
                customer_id=x_customer_id.strip(),
                display_name="Customer",
            )

    raise AuthenticationError("Authentication required. Provide a Bearer token from POST /api/auth/token.")


def require_reviewer(principal: Principal = Depends(get_current_principal)) -> Principal:
    if not principal.is_reviewer:
        raise AuthorizationError("Reviewer or administrator role required.")
    return principal
