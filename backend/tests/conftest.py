from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.security import Principal
from app.database.base import Base
from app.database.session import build_engine, get_db
from app.main import app
from app.models.customer import Customer
from app.models.enums import OrderStatus, PaymentStatus, RefundStatus, ShipmentStatus
from app.models.order import Order, OrderItem, Payment, Refund, Shipment


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "test_support.db"


@pytest.fixture
def db_url(db_path):
    return f"sqlite:///{db_path.as_posix()}"


@pytest.fixture
def engine(db_url):
    eng = build_engine(db_url)
    Base.metadata.create_all(bind=eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session_factory(engine):
    return sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


@pytest.fixture
def db(session_factory):
    with session_factory() as session:
        yield session


@pytest.fixture
def client(session_factory):
    def _override_get_db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


@pytest.fixture
def reviewer_principal():
    return Principal(subject="reviewer:test", role="reviewer", display_name="Test Reviewer")


def create_customer(db, name: str = "Alice Tester", email: str = "alice@example.com") -> Customer:
    cust = Customer(name=name, email=email, phone="+1-555-000-0001")
    db.add(cust)
    db.flush()
    return cust


def create_order(
    db,
    customer: Customer,
    *,
    order_number: str = "ORD-20001",
    amount: str = "75.00",
    order_status: OrderStatus = OrderStatus.DELIVERED,
    payment_status: PaymentStatus = PaymentStatus.PAID,
    shipment_status: ShipmentStatus = ShipmentStatus.DELIVERED,
    delivery_days_ago: int | None = 5,
    order_days_ago: int = 10,
    fraud_flag: bool = False,
    with_prior_refund: bool = False,
) -> Order:
    now = datetime.now(timezone.utc)
    amt = Decimal(amount)
    delivery_dt = now - timedelta(days=delivery_days_ago) if delivery_days_ago is not None else None
    order = Order(
        customer_id=customer.id,
        order_number=order_number,
        order_status=order_status,
        total_amount=amt,
        order_date=now - timedelta(days=order_days_ago),
        delivery_date=delivery_dt,
        fraud_flag=fraud_flag,
        fraud_reason="Suspicious chargeback velocity" if fraud_flag else None,
    )
    db.add(order)
    db.flush()
    db.add(OrderItem(order_id=order.id, product_name="Test Gadget", quantity=1, unit_price=amt))
    db.add(
        Payment(
            order_id=order.id,
            payment_method="Visa •••• 4242",
            payment_status=payment_status,
            amount=amt,
            transaction_reference=f"TXN-{order_number}-001",
        )
    )
    db.add(
        Shipment(
            order_id=order.id,
            tracking_number=f"TRK-{order_number}",
            carrier="FedEx",
            shipment_status=shipment_status,
            shipped_items_summary="1x Test Gadget",
            estimated_delivery=now + timedelta(days=2),
            actual_delivery=delivery_dt,
        )
    )
    if with_prior_refund:
        db.add(
            Refund(
                order_id=order.id,
                customer_id=customer.id,
                amount=amt,
                refund_status=RefundStatus.COMPLETED,
                reason="Prior refund",
                idempotency_key=f"prior:{order_number}",
            )
        )
    db.commit()
    return order
