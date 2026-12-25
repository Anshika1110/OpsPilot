"""Prepare ticket activity for the compact, expandable history."""
from datetime import datetime, timezone


def _display_time(value):
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return moment.astimezone(timezone.utc).strftime("%b %d, %Y · %H:%M:%S UTC")
    except (AttributeError, ValueError):
        return str(value or "Time unavailable")


def activity_updates(activities):
    """Return all recorded events, newest first, with readable UTC timestamps."""
    return [
        {
            "action": str(item.get("action") or "Activity"),
            "detail": str(item.get("detail") or "No additional details."),
            "time": _display_time(item.get("created_at")),
        }
        for item in reversed(activities)
    ]
