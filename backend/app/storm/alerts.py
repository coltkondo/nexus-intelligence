"""Application-only classification and ordering for official alerts.

The provider's event, severity, urgency and message text are never rewritten.
These helpers only classify and order records for display.
"""

from app.storm.providers.base import AlertRecord

SAFETY_NOTICE = (
    "NEXUS is informational and is not a replacement for official emergency "
    "warning channels. Follow instructions from local emergency officials."
)

_SEVERITY_RANK = {
    "extreme": 4,
    "severe": 3,
    "moderate": 2,
    "minor": 1,
}
_KIND_RANK = {
    "warning": 3,
    "watch": 2,
    "advisory": 1,
    "statement": 0,
}


def alert_kind(event: str | None) -> str:
    """Return the official event family without changing the event text."""
    value = (event or "").lower()
    if "warning" in value:
        return "warning"
    if "watch" in value:
        return "watch"
    if "advisory" in value:
        return "advisory"
    if "statement" in value:
        return "statement"
    return "other"


def alert_display_priority(record: AlertRecord) -> int:
    """Order display by official severity, event family and update state."""
    severity = _SEVERITY_RANK.get((record.severity or "").strip().lower(), 0)
    kind = _KIND_RANK.get(alert_kind(record.event), 0)
    update = 1 if (record.message_type or "").strip().lower() == "update" else 0
    return severity * 100 + kind * 10 + update


def kind_rank(kind: str | None) -> int:
    return _KIND_RANK.get((kind or "").lower(), 0)


def severity_rank(severity: str | None) -> int:
    return _SEVERITY_RANK.get((severity or "").lower(), 0)
