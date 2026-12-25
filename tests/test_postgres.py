"""Optional PostgreSQL integration test against a dedicated, disposable database."""
import os
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from fastapi.testclient import TestClient
from backend.database import Base, get_db
from backend.main import app
from backend.models import Ticket, User
from backend.auth import password_hasher
from uuid import uuid4

@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="Set TEST_POSTGRES_URL to a disposable PostgreSQL database")
def test_postgres_ticket_persists_across_sessions(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    engine = create_engine(os.environ["TEST_POSTGRES_URL"])
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    username = f"test-{uuid4().hex}"
    with factory() as db:
        db.add(User(id=str(uuid4()), username=username, password_hash=password_hasher.hash("temporary-test-password"), role="agent", active=True, must_change_password=False, failed_attempts=0))
        db.commit()
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            login = client.post("/auth/login", json={"username": username, "password": "temporary-test-password"})
            assert login.status_code == 200
            client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
            response = client.post("/tickets", json={"customer_name": username, "customer_email": "test@example.com", "subject": "Payment error", "description": "The payment was deducted twice."})
            assert response.status_code == 201
            ticket_id = response.json()["id"]
            low = client.post("/tickets", json={"customer_name": username, "customer_email": "test@example.com", "subject": "General question", "description": "Please share information about your service."})
            assert low.status_code == 201 and low.json()["priority"] == "Low"
            queue = client.get("/tickets/page", params={"q": username, "sort": "priority", "page_size": 1}).json()
            assert queue["items"][0]["id"] == ticket_id
            anchored = client.get("/tickets/page", params={"q": username, "sort": "priority", "page_size": 1, "anchor_id": low.json()["id"]}).json()
            assert anchored["page"] == 2 and anchored["items"][0]["id"] == low.json()["id"]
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


@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="Set TEST_POSTGRES_URL to a disposable PostgreSQL database")
def test_postgres_concurrent_failed_logins_lock_account(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from backend.auth import MAX_FAILURES

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    engine = create_engine(os.environ["TEST_POSTGRES_URL"])
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    username = f"test-{uuid4().hex}"
    user_id = str(uuid4())
    with factory() as db:
        db.add(User(id=user_id, username=username, password_hash=password_hasher.hash("temporary-test-password"), role="viewer", active=True, must_change_password=False, failed_attempts=0))
        db.commit()
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            def fail_login(_):
                return client.post("/auth/login", json={"username": username, "password": "wrong-password"}).status_code
            with ThreadPoolExecutor(max_workers=MAX_FAILURES) as pool:
                assert list(pool.map(fail_login, range(MAX_FAILURES))) == [401] * MAX_FAILURES
            assert client.post("/auth/login", json={"username": username, "password": "temporary-test-password"}).status_code == 401
        with factory() as db:
            account = db.get(User, user_id)
            assert account.failed_attempts == MAX_FAILURES
            assert account.locked_until is not None
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
