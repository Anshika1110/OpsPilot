from unittest.mock import patch
from streamlit.testing.v1 import AppTest

def test_dashboard_renders_empty_workspace():
    class Response:
        def raise_for_status(self):
            pass
        def json(self):
            return {"total": 0, "open": 0, "resolved": 0, "resolution_rate": 0, "categories": [], "sentiments": [], "departments": [], "priorities": [], "resolution_trend": []}
    class EmptyTickets(Response):
        def json(self):
            return []
    def mock_request(method, url, **kwargs):
        return EmptyTickets() if url.endswith("/tickets") else Response()
    with patch("httpx.request", side_effect=mock_request):
        app = AppTest.from_file("frontend/app.py", default_timeout=15).run()
    assert not app.exception
    assert "OpsPilot" in app.title[0].value
