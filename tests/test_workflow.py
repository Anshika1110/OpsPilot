import os
os.environ["DATABASE_URL"] = "sqlite://"
os.environ.pop("GEMINI_API_KEY", None)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from backend.database import Base, get_db
from backend.main import app
from backend.auth import password_hasher
from backend.models import User

@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)
    with session() as db:
        db.add(User(id="test-admin", username="test-admin", password_hash=password_hasher.hash("temporary-test-password"), role="admin", active=True, must_change_password=False, failed_attempts=0))
        db.commit()
    def override():
        with session() as db:
            yield db
    app.dependency_overrides[get_db] = override
    with TestClient(app) as test_client:
        login = test_client.post("/auth/login", json={"username": "test-admin", "password": "temporary-test-password"})
        assert login.status_code == 200
        test_client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()

def test_customer_to_resolution_and_metrics(client):
    payload = {"customer_name": "Aarav", "customer_email": "aarav@example.com", "subject": "Payment issue", "description": "My payment was deducted and the order is unconfirmed."}
    response = client.post("/tickets", json=payload)
    assert response.status_code == 201
    ticket = response.json()
    assert (ticket["category"], ticket["department"], ticket["priority"], ticket["intelligence_mode"]) == ("Billing", "Finance", "High", "Rule-Based")
    ticket_id = ticket["id"]
    assert client.post(f"/tickets/{ticket_id}/resolve").status_code == 409
    assert client.put(f"/tickets/{ticket_id}/draft", json={"response_draft": "We are checking your payment."}).status_code == 200
    assert client.post(f"/tickets/{ticket_id}/approve").json()["status"] == "Approved"
    assert client.post(f"/tickets/{ticket_id}/resolve").json()["status"] == "Resolved"
    assert client.get("/analytics/summary").json()["resolution_rate"] == 100
    detail = client.get(f"/tickets/{ticket_id}").json()
    assert [x["action"] for x in detail["activities"]] == ["Created", "Analyzed and routed", "Draft edited", "Response approved", "Resolved"]


def test_validation_and_missing_ticket(client):
    response = client.post("/tickets", json={"customer_name": "  ", "customer_email": "invalid", "subject": "x", "description": ""})
    assert response.status_code == 422
    assert client.get("/tickets/missing").status_code == 404
    assert client.post("/public/tickets", json={}).status_code == 404


def test_ticket_pagination_reaches_past_500_and_filters_before_paginating(client):
    from datetime import datetime, timezone
    from backend.models import Ticket

    session_generator = app.dependency_overrides[get_db]()
    db = next(session_generator)
    timestamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
    db.add_all([
        Ticket(id=f"{index:036d}", customer_name="Example", customer_email="test@example.com",
               subject=f"Request {index}", description="A fictional support request.",
               status="Resolved" if index < 17 else "Open", category="General", sentiment="Neutral",
               priority="Low", department="Customer Success", summary="Example", recommendation="Review",
               response_draft="We will review this request.", intelligence_mode="Rule-Based",
               created_at=timestamp, updated_at=timestamp)
        for index in range(517)
    ])
    db.commit()
    session_generator.close()
    pages = [client.get("/tickets/page", params={"page": page, "page_size": 100}).json() for page in range(1, 7)]
    ids = [item["id"] for page in pages for item in page["items"]]
    assert len(ids) == 517 and len(set(ids)) == 517
    assert ids == sorted(ids, reverse=True)
    assert pages[0]["total"] == 517 and pages[-1]["pages"] == 6
    assert len(client.get("/tickets").json()) == 500
    resolved = client.get("/tickets/page", params={"view": "resolved", "page_size": 10}).json()
    assert resolved["total"] == 17 and all(item["status"] == "Resolved" for item in resolved["items"])
    anchored = client.get("/tickets/page", params={"anchor_id": ids[-1], "page_size": 10}).json()
    assert anchored["page"] == 52 and any(item["id"] == ids[-1] for item in anchored["items"])
    assert client.get("/tickets/page", params={"page": 999, "page_size": 100}).json()["page"] == 6
    assert client.get("/tickets/page", params={"page": 0}).status_code == 422
    assert client.get("/tickets/page", params={"page_size": 101}).status_code == 422


def test_priority_queue_orders_across_pages_and_opens_the_right_anchor(client):
    from datetime import datetime, timedelta, timezone
    from backend.models import Ticket

    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    priorities = ["Low", "High", "Critical", "Medium", "High", "Low"]
    for index, priority in enumerate(priorities):
        db.add(Ticket(id=f"{index:036d}", customer_name="Example", customer_email="test@example.com",
                      subject=f"Request {index}", description="A fictional support request.",
                      status="Open", category="General", sentiment="Neutral", priority=priority,
                      department="Customer Success", summary="Example", recommendation="Review",
                      response_draft="We will review this request.", intelligence_mode="Rule-Based",
                      created_at=base + timedelta(minutes=index), updated_at=base))
    db.commit()
    generator.close()

    params = {"sort": "priority", "page_size": 2}
    pages = [client.get("/tickets/page", params={**params, "page": n}).json() for n in (1, 2, 3)]
    ordered = [item["id"] for page in pages for item in page["items"]]
    assert ordered == [f"{index:036d}" for index in (2, 4, 1, 3, 5, 0)]
    for index, ticket_id in enumerate(ordered):
        result = client.get("/tickets/page", params={**params, "anchor_id": ticket_id}).json()
        assert result["page"] == index // 2 + 1
        assert ticket_id in [item["id"] for item in result["items"]]
    filtered = client.get("/tickets/page", params={**params, "priority": "High"}).json()
    assert [item["id"] for item in filtered["items"]] == [f"{index:036d}" for index in (4, 1)]
    assert client.get("/tickets/page", params={"sort": "unsupported"}).status_code == 422

def test_changed_draft_requires_fresh_approval(client):
    payload = {"customer_name": "Sana", "customer_email": "sana@example.com", "subject": "Delivery delay", "description": "My delivery is delayed and I need help."}
    ticket_id = client.post("/tickets", json=payload).json()["id"]
    client.post(f"/tickets/{ticket_id}/approve")
    assert client.put(f"/tickets/{ticket_id}/draft", json={"response_draft": "Checking your delivery."}).json()["status"] == "In Review"
    assert client.post(f"/tickets/{ticket_id}/resolve").status_code == 409

def test_approve_current_draft_and_filter(client):
    payload = {"customer_name": "Mira", "customer_email": "mira@example.com", "subject": "Delivery delay", "description": "My shipment is delayed and I need help."}
    ticket_id = client.post("/tickets", json=payload).json()["id"]
    result = client.post(f"/tickets/{ticket_id}/approve", json={"response_draft": "We will check your shipment."})
    assert result.json()["response_draft"] == "We will check your shipment."
    assert result.json()["status"] == "Approved"
    assert len(client.get("/tickets", params={"department": "Logistics", "status": "Approved"}).json()) == 1
    assert client.get("/tickets", params={"department": "Finance"}).json() == []

def test_invalid_gemini_output_falls_back(client, monkeypatch):
    from backend import intelligence
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    class FakeResponse:
        def raise_for_status(self):
            return None
        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": '{"category":"not-supported"}'}]}}]}
    class FakeClient:
        def __init__(self, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def post(self, *args, **kwargs):
            return FakeResponse()
    monkeypatch.setattr(intelligence.httpx, "AsyncClient", FakeClient)
    payload = {"customer_name": "Sana", "customer_email": "sana@example.com", "subject": "Delivery delay", "description": "My shipment is delayed and I need help."}
    ticket = client.post("/tickets", json=payload).json()
    assert ticket["intelligence_mode"] == "Rule-Based"
    assert ticket["department"] == "Logistics"

def test_valid_gemini_output_is_used(client, monkeypatch):
    import json
    from backend import intelligence
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    analysis = {"category": "Billing", "sentiment": "Negative", "priority": "High", "department": "Finance", "summary": "Customer reports a duplicate payment.", "recommendation": "Verify the transaction details.", "response_draft": "We will check the payment."}
    class FakeResponse:
        def raise_for_status(self):
            pass
        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": json.dumps(analysis)}]}}]}
    class FakeClient:
        def __init__(self, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def post(self, *args, **kwargs):
            return FakeResponse()
    monkeypatch.setattr(intelligence.httpx, "AsyncClient", FakeClient)
    payload = {"customer_name": "Aarav", "customer_email": "aarav@example.com", "subject": "Payment", "description": "I was charged twice for this order."}
    ticket = client.post("/tickets", json=payload).json()
    assert ticket["intelligence_mode"] == "Gemini AI"
    assert ticket["recommendation"] == analysis["recommendation"]

def test_mismatched_ai_routing_is_rejected():
    from pydantic import ValidationError
    from backend.schemas import Analysis
    with pytest.raises(ValidationError):
        Analysis(category="Billing", sentiment="Negative", priority="High", department="Logistics", summary="Payment problem", recommendation="Verify payment", response_draft="We are checking.")

def test_unavailable_gemini_does_not_block_ticket_creation(client, monkeypatch):
    import httpx
    from backend import intelligence
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    class FakeClient:
        def __init__(self, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def post(self, *args, **kwargs):
            raise httpx.ConnectTimeout("Provider unavailable")
    monkeypatch.setattr(intelligence.httpx, "AsyncClient", FakeClient)
    payload = {"customer_name": "Aarav", "customer_email": "aarav@example.com", "subject": "Payment", "description": "My payment was deducted but my order is not confirmed."}
    response = client.post("/tickets", json=payload)
    assert response.status_code == 201
    assert response.json()["intelligence_mode"] == "Rule-Based"

def test_rule_based_response_reflects_damaged_item(client):
    payload = {"customer_name": "Mira", "customer_email": "mira@example.com", "subject": "Order arrived", "description": "My item arrived damaged and broken."}
    ticket = client.post("/tickets", json=payload).json()
    assert ticket["category"] == "Returns"
    assert ticket["sentiment"] == "Negative"
    assert ticket["priority"] == "Medium"
    assert "returns team" in ticket["response_draft"]

def test_streamlit_submission_reaches_api_and_database(client, monkeypatch):
    from urllib.parse import urlsplit
    import httpx
    from streamlit.testing.v1 import AppTest

    def bridge(method, url, **kwargs):
        return client.request(method, urlsplit(url).path, params=kwargs.get("params"), json=kwargs.get("json"))

    monkeypatch.setattr(httpx, "request", bridge)
    app = AppTest.from_file("frontend/app.py", default_timeout=15)
    app.session_state["access_token"] = client.headers["Authorization"].split()[1]
    app.run()
    app.sidebar.radio[0].set_value("Create ticket").run()
    app.text_input[0].set_value("Aarav")
    app.text_input[1].set_value("aarav@example.com")
    app.text_input[2].set_value("Payment issue")
    app.text_area[0].set_value("My payment was deducted but the order is unconfirmed.")
    app.button[0].click().run()
    assert not app.exception
    assert "Ticket created" in app.success[0].value
    assert client.get("/analytics/summary").json()["total"] == 1
    app.sidebar.radio[0].set_value("Ticket management").run()
    assert not app.exception
    assert "Payment issue" in app.subheader[0].value
    assert any("New request" in item.value and "op-workflow" in item.value for item in app.markdown)
    assert next(button for button in app.button if button.label == "Resolve ticket").disabled
    next(button for button in app.button if button.label == "Save draft").click().run()
    assert any("Response needs review" in item.value for item in app.markdown)
    app.text_area[0].set_value("We will verify your payment.")
    next(button for button in app.button if button.label == "Approve current draft").click().run()
    assert not app.exception
    assert any("Response approved" in item.value and "op-workflow" in item.value for item in app.markdown)
    assert not next(button for button in app.button if button.label == "Resolve ticket").disabled
    next(button for button in app.button if button.label == "Resolve ticket").click().run()
    assert not app.exception
    assert any("Work complete" in item.value for item in app.markdown)
    assert app.text_area[0].disabled
    assert client.get("/analytics/summary").json()["resolved"] == 1
    ticket = client.get("/tickets").json()[0]
    assert ticket["response_draft"] == "We will verify your payment."
    updates = list(reversed(ticket["activities"]))
    labels = [element.label for element in app.expander]
    assert labels[-3:] == [item["action"] for item in updates[:3]]
    assert "Created" not in labels
    next(toggle for toggle in app.toggle if toggle.label == f"Show all {len(updates)} updates").set_value(True).run()
    assert not app.exception
    assert [element.label for element in app.expander][-len(updates):] == [item["action"] for item in updates]
