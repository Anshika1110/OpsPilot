from unittest.mock import patch
from streamlit.testing.v1 import AppTest

def test_sign_in_welcome_and_autofill_hints():
    app = AppTest.from_file("frontend/app.py", default_timeout=15).run()
    assert not app.exception
    welcome = next(item.value for item in app.sidebar.markdown if "op-welcome-title" in item.value)
    assert "A clearer day" in welcome
    assert "Organize requests" in welcome
    assert "Review with confidence" in welcome
    assert "Keep work moving" in welcome
    assert app.text_input[0].proto.autocomplete == "username"
    assert app.text_input[1].proto.autocomplete == "current-password"

def test_dashboard_renders_empty_workspace():
    class Response:
        status_code = 200
        def raise_for_status(self):
            pass
        def json(self):
            return {"total": 0, "open": 0, "resolved": 0, "resolution_rate": 0, "categories": [], "sentiments": [], "departments": [], "priorities": [], "resolution_trend": []}
    class EmptyTickets(Response):
        def json(self):
            return []
    class EmptyTicketPage(Response):
        def json(self):
            return {"items": [], "total": 0, "page": 1, "page_size": 5, "pages": 0}
    def mock_request(method, url, **kwargs):
        if url.endswith("/auth/me"):
            class UserResponse(Response):
                def json(self):
                    return {"id": "test", "username": "agent", "role": "agent", "active": True, "must_change_password": False}
            return UserResponse()
        if url.endswith("/tickets/page"):
            return EmptyTicketPage()
        return EmptyTickets() if url.endswith("/tickets") else Response()
    with patch("httpx.request", side_effect=mock_request):
        app = AppTest.from_file("frontend/app.py", default_timeout=15)
        app.session_state["access_token"] = "test-token"
        app.run()
    assert not app.exception
    assert app.title[0].value == "Your support at a glance"
