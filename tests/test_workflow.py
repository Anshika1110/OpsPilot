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
    app.text_area[0].set_value("We will verify your payment.")
    next(button for button in app.button if button.label == "Approve current draft").click().run()
    assert not app.exception
    next(button for button in app.button if button.label == "Resolve ticket").click().run()
    assert not app.exception
    assert client.get("/analytics/summary").json()["resolved"] == 1
    assert client.get("/tickets").json()[0]["response_draft"] == "We will verify your payment."
