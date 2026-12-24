"""Optional PostgreSQL integration test against a dedicated, disposable database."""
import os
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from fastapi.testclient import TestClient
from backend.database import Base, get_db
from backend.main import app
from backend.models import Ticket

@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="Set TEST_POSTGRES_URL to a disposable PostgreSQL database")
def test_postgres_ticket_persists_across_sessions(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    engine = create_engine(os.environ["TEST_POSTGRES_URL"])
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            response = client.post("/tickets", json={"customer_name": "Test Customer", "customer_email": "test@example.com", "subject": "Payment error", "description": "The payment was deducted twice."})
            assert response.status_code == 201
            ticket_id = response.json()["id"]
            approved = client.post(f"/tickets/{ticket_id}/approve", json={"response_draft": "We are verifying the payment."})
            assert approved.status_code == 200
            resolved = client.post(f"/tickets/{ticket_id}/resolve")
            assert resolved.status_code == 200
        with Session(engine) as session:
            ticket = session.scalar(select(Ticket).where(Ticket.id == ticket_id))
            assert ticket is not None
            assert ticket.department == "Finance"
            assert ticket.status == "Resolved"
            assert ticket.response_draft == "We are verifying the payment."
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
