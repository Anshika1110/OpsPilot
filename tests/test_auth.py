from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.auth import MAX_FAILURES, now_utc, password_hasher, token_digest
from backend.database import Base, get_db
from backend.main import app
from backend.models import User, UserSession


@pytest.fixture
def auth_client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    hashed = password_hasher.hash("correct-test-password")
    with factory() as db:
        for role in ("viewer", "agent", "admin"):
            db.add(User(id=role, username=role, password_hash=hashed, role=role, active=True, must_change_password=False, failed_attempts=0))
        db.commit()
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            yield client, factory
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def login(client, username, password="correct-test-password"):
    response = client.post("/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.mark.parametrize("method,path", [
    ("get", "/tickets"), ("get", "/tickets/anything"), ("post", "/tickets"),
    ("put", "/tickets/anything/draft"), ("post", "/tickets/anything/approve"),
    ("post", "/tickets/anything/reject"), ("post", "/tickets/anything/regenerate"),
    ("post", "/tickets/anything/resolve"), ("get", "/analytics/summary"),
    ("get", "/admin/users"), ("post", "/admin/users"), ("post", "/admin/users/anything/disable"),
])
def test_protected_routes_reject_anonymous_requests(auth_client, method, path):
    client, _ = auth_client
    response = client.request(method, path)
    assert response.status_code == 401


def test_viewer_can_read_but_cannot_write_or_manage_accounts(auth_client):
    client, _ = auth_client
    viewer = login(client, "viewer")
    assert client.get("/tickets", headers=viewer).status_code == 200
    assert client.get("/analytics/summary", headers=viewer).status_code == 200
    payload = {"customer_name": "Test", "customer_email": "test@example.com", "subject": "Payment", "description": "A fictional payment problem."}
    assert client.post("/tickets", headers=viewer, json=payload).status_code == 403
    assert client.post("/tickets/missing/approve", headers=viewer).status_code == 403
    assert client.get("/admin/users", headers=viewer).status_code == 403
    agent = login(client, "agent")
    assert client.post("/tickets", headers=agent, json=payload).status_code == 201
    assert client.get("/admin/users", headers=agent).status_code == 403


def test_new_account_must_change_password_and_can_be_disabled(auth_client):
    client, _ = auth_client
    admin = login(client, "admin")
    created = client.post("/admin/users", headers=admin, json={"username": "new-agent", "role": "agent", "password": "temporary-test-password"})
    assert created.status_code == 201
    assert "password_hash" not in created.json()
    user_id = created.json()["id"]
    temporary = login(client, "new-agent", "temporary-test-password")
    assert client.get("/tickets", headers=temporary).status_code == 403
    assert client.post("/auth/change-password", headers=temporary, json={"current_password": "temporary-test-password", "new_password": "a-new-test-password"}).status_code == 204
    assert client.get("/auth/me", headers=temporary).status_code == 401
    assert client.post("/auth/login", json={"username": "new-agent", "password": "temporary-test-password"}).status_code == 401
    active = login(client, "new-agent", "a-new-test-password")
    assert client.get("/tickets", headers=active).status_code == 200
    assert client.post(f"/admin/users/{user_id}/disable", headers=admin).status_code == 204
    assert client.get("/tickets", headers=active).status_code == 401
    assert client.post("/auth/login", json={"username": "new-agent", "password": "a-new-test-password"}).status_code == 401
    assert client.post("/admin/users/admin/disable", headers=admin).status_code == 409


def test_sessions_expire_and_logout_revokes_them(auth_client):
    client, factory = auth_client
    first = login(client, "agent")
    assert client.post("/auth/logout", headers=first).status_code == 204
    assert client.get("/auth/me", headers=first).status_code == 401
    second = login(client, "agent")
    token = second["Authorization"].split()[1]
    with factory() as db:
        stored = db.get(UserSession, token_digest(token))
        assert stored.token_hash != token
        stored.expires_at = now_utc() - timedelta(seconds=1)
        db.commit()
    assert client.get("/auth/me", headers=second).status_code == 401


def test_account_lockout_after_failed_passwords(auth_client):
    client, _ = auth_client
    for _ in range(MAX_FAILURES):
        assert client.post("/auth/login", json={"username": "agent", "password": "wrong-password"}).status_code == 401
    assert client.post("/auth/login", json={"username": "agent", "password": "correct-test-password"}).status_code == 401


def test_dashboard_login_and_logout_use_real_api(auth_client, monkeypatch):
    from urllib.parse import urlsplit
    import httpx
    from streamlit.testing.v1 import AppTest

    client, _ = auth_client
    def bridge(method, url, **kwargs):
        return client.request(method, urlsplit(url).path, params=kwargs.get("params"), json=kwargs.get("json"), headers=kwargs.get("headers"))
    monkeypatch.setattr(httpx, "request", bridge)
    dashboard = AppTest.from_file("frontend/app.py", default_timeout=15).run()
    assert not dashboard.exception
    assert not dashboard.sidebar.radio
    dashboard.text_input[0].set_value("agent")
    dashboard.text_input[1].set_value("correct-test-password")
    dashboard.button[0].click().run()
    assert not dashboard.exception
    assert dashboard.sidebar.radio[0].value == "Overview"
    dashboard.sidebar.button[0].click().run()
    assert not dashboard.exception
    assert not dashboard.sidebar.radio
    assert dashboard.header[0].value == "Sign in"


def test_bootstrap_only_creates_first_administrator(monkeypatch, capsys):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    from backend import bootstrap_admin

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(bootstrap_admin, "engine", engine)
    monkeypatch.setattr(bootstrap_admin, "SessionLocal", factory)
    monkeypatch.setattr("builtins.input", lambda _: "First.Admin")
    monkeypatch.setattr(bootstrap_admin, "getpass", lambda _: "temporary-test-password")
    try:
        bootstrap_admin.main()
        with factory() as db:
            account = db.query(User).one()
            assert account.username == "first.admin"
            assert account.role == "admin" and account.must_change_password
            assert password_hasher.verify("temporary-test-password", account.password_hash)
        assert "temporary-test-password" not in capsys.readouterr().out
        with pytest.raises(SystemExit, match="only available for a new installation"):
            bootstrap_admin.main()
    finally:
        engine.dispose()


def test_dashboard_does_not_echo_invalid_passwords(auth_client, monkeypatch):
    from urllib.parse import urlsplit
    import httpx
    from streamlit.testing.v1 import AppTest

    client, _ = auth_client
    token = login(client, "admin")["Authorization"].split()[1]
    def bridge(method, url, **kwargs):
        return client.request(method, urlsplit(url).path, params=kwargs.get("params"), json=kwargs.get("json"), headers=kwargs.get("headers"))
    monkeypatch.setattr(httpx, "request", bridge)
    dashboard = AppTest.from_file("frontend/app.py", default_timeout=15)
    dashboard.session_state["access_token"] = token
    dashboard.run()
    dashboard.sidebar.radio[0].set_value("Administration").run()
    dashboard.text_input[0].set_value("test-user")
    dashboard.text_input[1].set_value("short-test")
    next(button for button in dashboard.button if button.label == "Create user").click().run()
    assert not dashboard.exception
    assert dashboard.error and "short-test" not in dashboard.error[0].value
