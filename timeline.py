"""User-confirmed periods and historical listening associations."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def validate_timeline(data):
    if not isinstance(data, list) or len(data) > 200:
        raise ValueError("La chronologie doit contenir au maximum 200 repères.")
    entries = []
    for item in data:
        if not isinstance(item, dict):
            raise ValueError("Repère invalide.")
        kind, label = item.get("kind"), item.get("label")
        if kind not in ("phase", "person") or not isinstance(label, str) or not 1 <= len(label.strip()) <= 60:
            raise ValueError("Indique un nom pour chaque repère.")
        try:
            start = date.fromisoformat(item.get("start"))
            end = date.fromisoformat(item["end"]) if item.get("end") else None
            if end and (end < start or end == date.max):
                raise ValueError
        except (ValueError, TypeError):
            raise ValueError("Vérifie les dates de début et de fin.") from None
        entries.append({
            "kind": kind, "label": label.strip(), "start": start.isoformat(),
            "end": end.isoformat() if end else "",
        })
    return entries


def intervals(entries, zone: ZoneInfo):
    for entry in entries:
        start = datetime.combine(date.fromisoformat(entry["start"]), time.min, zone)
        end = datetime.combine(date.fromisoformat(entry["end"]) + timedelta(days=1), time.min, zone) if entry["end"] else None
        yield entry["label"], start.timestamp(), end.timestamp() if end else float("inf")
