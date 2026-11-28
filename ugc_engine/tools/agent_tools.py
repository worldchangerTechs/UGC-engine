"""Functions the agents can call."""
from google.adk.tools.tool_context import ToolContext
from .. import store
from datetime import datetime, timezone, timedelta
from . import publisher

def approve_draft(tool_context: ToolContext) -> dict:
    """Call ONLY when every draft passes the QA checklist. Ends the revise loop."""
    tool_context.actions.escalate = True
    return {"status": "approved"}

def queue_post(platform: str, caption: str, media_prompt: str, scheduled_for_iso: str, script: str = "") -> dict:
    """Add a finished brief to the publishing queue.

    Args:
        platform: e.g. tiktok, instagram.
        caption: final caption with hashtags.
        media_prompt: description of the video/image to produce.
        scheduled_for_iso: ISO-8601 UTC time to publish.
        script: spoken script for the generated UGC video.
    """
    if platform not in {"tiktok", "instagram", "youtube", "facebook", "threads"}:
        raise ValueError(f"Unsupported publishing platform: {platform}")
    try:
        scheduled=datetime.fromisoformat(scheduled_for_iso.replace("Z","+00:00"))
        if scheduled.tzinfo is None: scheduled=scheduled.replace(tzinfo=timezone.utc)
        scheduled=scheduled.astimezone(timezone.utc)
    except Exception as exc:
        raise ValueError("scheduled_for_iso must be a valid ISO-8601 datetime") from exc
    now=datetime.now(timezone.utc)
    if scheduled<=now or scheduled>now+timedelta(days=365):
        raise ValueError("scheduled_for_iso must be in the future and within 365 days")
    scheduled_for_iso=scheduled.isoformat()
    creator = store.get_json_setting("creator", {"require_manual_approval": True})
    status = "pending" if creator.get("require_manual_approval", True) else "approved"
    from datetime import datetime, timezone
    try:
        dt=datetime.fromisoformat(scheduled_for_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
        scheduled_for_iso=dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except Exception:
        raise ValueError("scheduled_for_iso must be a valid ISO-8601 datetime")
    pid = store.add_post(platform, caption, media_prompt, scheduled_for_iso, status, post_type="brief", script=script)
    return {"post_id": pid, "status": status}

def get_recent_metrics() -> dict:
    """Refresh and return performance of recently published posts."""
    rows = []
    for p in store.published_posts():
        if p.get("provider_id_type") not in ("", "request_id") or not p.get("job_id"):
            continue
        m = publisher.fetch_metrics(p["job_id"])
        if not m.get("error"):
            store.save_metrics(p["id"], m)
        rows.append({"id": p["id"], "platform": p["platform"],
                     "caption": p["caption"][:140], "metrics": m})
    return {"posts": rows}

def save_learning(insight: str) -> dict:
    """Store one concrete, reusable lesson (e.g. 'questions in the first 2s beat statements')."""
    store.add_learning(insight)
    return {"saved": True}
