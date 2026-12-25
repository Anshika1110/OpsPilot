from unittest.mock import patch
from streamlit.testing.v1 import AppTest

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
    def mock_request(method, url, **kwargs):
        if url.endswith("/auth/me"):
            class UserResponse(Response):
                def json(self):
                    return {"id": "test", "username": "agent", "role": "agent", "active": True, "must_change_password": False}
            return UserResponse()
        return EmptyTickets() if url.endswith("/tickets") else Response()
    with patch("httpx.request", side_effect=mock_request):
        app = AppTest.from_file("frontend/app.py", default_timeout=15)
        app.session_state["access_token"] = "test-token"
        app.run()
    assert not app.exception
    assert "OpsPilot" in app.title[0].value
