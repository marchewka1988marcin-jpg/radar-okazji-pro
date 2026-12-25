"""Discovery freshness, independent of catalog publication and maintenance."""
from datetime import datetime, timezone

LIMITS = {"public_at": 75, "market_at": 75}


def catalog_age_minutes(value, now):
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            return None
        return (now - stamp).total_seconds() / 60
    except (ValueError, TypeError, OverflowError):
        return None


def discovery_freshness(data, source, error=None, now=None):
    now = now or datetime.now(timezone.utc)
    source_health = data.get("source_health") or {}
    pipeline = source_health.get("pipeline", {}) if isinstance(source_health, dict) else {}
    if not isinstance(pipeline, dict):
        pipeline = {}
    diagnostics = source_health.get("diagnostics") if isinstance(source_health, dict) else None
    incomplete = sorted(key for key, report in (diagnostics or {}).items()
                        if isinstance(report, dict) and report.get("status") in ("partial", "error")) if isinstance(diagnostics, dict) else []
    phases = {}
    for key, limit in LIMITS.items():
        timestamp = pipeline.get(key)
        age = catalog_age_minutes(timestamp, now)
        status = ("unknown" if age is None or age < 0 else
                  "current" if age < limit else "delayed")
        phases[key] = {"at": timestamp if isinstance(timestamp, str) else None,
                       "age_minutes": round(age, 1) if age is not None else None,
                       "limit_minutes": limit, "status": status}
    if not data.get("updated_at"):
        state = "warming_up" if source == "unknown" and not error else "unavailable"
    elif source != "github_raw" or error or data.get("warning"):
        state = "backup"
    elif any(phase["status"] == "delayed" for phase in phases.values()):
        state = "delayed"
    elif any(phase["status"] == "unknown" for phase in phases.values()):
        state = "unknown"
    elif incomplete:
        state = "partial"
    else:
        state = "current"
    return {"state": state, "fresh": state == "current", "phases": phases, "incomplete_sources": incomplete}
