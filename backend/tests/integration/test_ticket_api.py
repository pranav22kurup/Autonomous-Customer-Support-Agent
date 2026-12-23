from tests.conftest import create_customer, create_order


def _mint_token(client, role: str, customer_id: str | None = None) -> dict[str, str]:
    payload = {"role": role}
    if customer_id:
        payload["customer_id"] = customer_id
    resp = client.post("/api/auth/token", json=payload)
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_health_and_ready(client):
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200


def test_ticket_lifecycle_and_customer_isolation(client, db):
    alice = create_customer(db, name="Alice", email="alice.api@example.com")
    bob = create_customer(db, name="Bob", email="bob.api@example.com")
    alice_order = create_order(db, alice, order_number="ORD-API-1", amount="55.00")
    bob_order = create_order(db, bob, order_number="ORD-API-2", amount="70.00")

    alice_hdrs = _mint_token(client, "customer", alice.id)
    bob_hdrs = _mint_token(client, "customer", bob.id)
    reviewer_hdrs = _mint_token(client, "reviewer")

    # Alice creates ticket for her own order
    resp = client.post(
        "/api/tickets",
        headers=alice_hdrs,
        json={
            "order_number": alice_order.order_number,
            "subject": "Need refund please",
            "message": f"Please refund ${alice_order.total_amount} for {alice_order.order_number}.",
            "priority": "MEDIUM",
        },
    )
    assert resp.status_code == 201
    ticket_id = resp.json()["id"]

    # Bob CANNOT access Alice's ticket, messages, order, or process it!
    assert client.get(f"/api/tickets/{ticket_id}", headers=bob_hdrs).status_code == 403
    assert client.get(f"/api/tickets/{ticket_id}/messages", headers=bob_hdrs).status_code == 403
    assert client.post(f"/api/tickets/{ticket_id}/messages", headers=bob_hdrs, json={"message": "hi"}).status_code == 403
    assert client.post(f"/api/tickets/{ticket_id}/process", headers=bob_hdrs).status_code == 403
    assert client.get(f"/api/orders/{alice_order.order_number}", headers=bob_hdrs).status_code == 403
    assert client.get("/api/approvals", headers=bob_hdrs).status_code == 403

    # Alice cannot create a ticket referencing Bob's order
    bad = client.post(
        "/api/tickets",
        headers=alice_hdrs,
        json={
            "order_number": bob_order.order_number,
            "subject": "Trying to access Bob order",
            "message": "Show me this order",
        },
    )
    assert bad.status_code == 403

    # Alice adds follow-up message
    msg_resp = client.post(
        f"/api/tickets/{ticket_id}/messages",
        headers=alice_hdrs,
        json={"message": "Thank you, checking in."},
    )
    assert msg_resp.status_code == 201
    msgs = client.get(f"/api/tickets/{ticket_id}/messages", headers=alice_hdrs).json()
    assert len(msgs) == 2

    # Process ticket end-to-end via API
    proc = client.post(f"/api/tickets/{ticket_id}/process", headers=alice_hdrs)
    assert proc.status_code == 200
    run = proc.json()
    assert run["run_status"] == "COMPLETED"
    assert len(run["logs"]) > 0

    # Bob CANNOT inspect Alice's agent run
    assert client.get(f"/api/agent-runs/{run['id']}", headers=bob_hdrs).status_code == 403

    # Alice's ticket is RESOLVED and Reviewer sees dashboard metrics
    assert client.get(f"/api/tickets/{ticket_id}", headers=alice_hdrs).json()["status"] == "RESOLVED"
    assert len(client.get(f"/api/tickets/{ticket_id}/runs", headers=reviewer_hdrs).json()) == 1
    metrics = client.get("/api/dashboard/metrics", headers=reviewer_hdrs)
    assert metrics.status_code == 200
    assert metrics.json()["total_tickets"] == 1
    assert metrics.json()["total_refunds_issued"] == 1
