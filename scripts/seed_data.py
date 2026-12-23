"""Reproducible CLI seed command: python scripts/seed_data.py"""
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import SessionLocal
from app.services.seed_service import seed_database


def main() -> None:
    with SessionLocal() as db:
        result = seed_database(db, create_demo_tickets=True)
    if result.get("skipped"):
        print(
            f"Database already seeded ({result['customers']} customers, "
            f"{result['orders']} orders, {result['tickets']} tickets). Skipping."
        )
    else:
        print(
            f"Seed complete: {result['customers']} customers, "
            f"{result['orders']} orders, {result['tickets']} demo tickets."
        )


if __name__ == "__main__":
    main()
