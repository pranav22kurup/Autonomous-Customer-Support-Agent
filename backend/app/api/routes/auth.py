from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.config import get_settings
from app.core.exceptions import NotFoundError, ValidationError
from app.core.security import Principal, create_access_token
from app.database.session import get_db
from app.repositories.customer_repo import CustomerRepository
from app.schemas.common import TokenRequest, TokenResponse

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/token", response_model=TokenResponse)
def issue_token(payload: TokenRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """
    Mint a signed JWT token for demo/reviewer or customer identity.
    Supports switching between reviewer and customer identities to verify RBAC scoping.
    """
    settings = get_settings()
    role = payload.role.strip().lower()
    if role not in ("customer", "reviewer", "admin"):
        raise ValidationError("role must be one of: customer, reviewer, admin")

    customer_id: str | None = None
    subject: str
    display_name: str

    if role == "customer":
        repo = CustomerRepository(db)
        customer = None
        if payload.customer_id:
            customer = repo.get_by_id(payload.customer_id)
        elif payload.email:
            customer = repo.get_by_email(payload.email)
        if customer is None:
            raise NotFoundError("Customer not found for customer token issuance.")
        customer_id = customer.id
        subject = f"customer:{customer.id}"
        display_name = customer.name
    else:
        subject = f"{role}:ops-console"
        display_name = "Support Reviewer" if role == "reviewer" else "Support Admin"

    expires_at = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_exp_minutes)
    token = create_access_token(
        subject=subject,
        role=role,  # type: ignore[arg-type]
        customer_id=customer_id,
        display_name=display_name,
    )
    return TokenResponse(
        access_token=token,
        role=role,
        customer_id=customer_id,
        display_name=display_name,
        expires_at=expires_at,
    )


@router.get("/me")
def get_me(principal: Principal = Depends(get_current_principal)) -> dict:
    return {
        "subject": principal.subject,
        "role": principal.role,
        "customer_id": principal.customer_id,
        "display_name": principal.display_name,
    }
