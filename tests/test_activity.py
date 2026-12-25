from frontend.opspilot_activity import activity_updates


def test_activity_keeps_every_event_and_formats_time_in_utc():
    records = [
        {"action": "Created", "detail": "Customer request received.", "created_at": "2026-01-01T12:00:00Z"},
        {"action": "Resolved", "detail": "No external action was performed.", "created_at": "2026-01-01T15:03:15+03:00"},
    ]
    updates = activity_updates(records)
    assert [item["action"] for item in updates] == ["Resolved", "Created"]
    assert updates[0]["detail"] == "No external action was performed."
    assert updates[0]["time"] == "Jan 01, 2026 · 12:03:15 UTC"
    assert records[0]["action"] == "Created"


def test_missing_activity_details_and_time_have_readable_fallbacks():
    assert activity_updates([{}]) == [{"action": "Activity", "detail": "No additional details.", "time": "Time unavailable"}]
