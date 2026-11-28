"""Functions the agents can call."""
from google.adk.tools.tool_context import ToolContext
from .. import store
from ..config import AUTO_APPROVE, POSTS_PER_CYCLE
from . import publisher

def approve_draft(tool_context: ToolContext) -> dict:
    """Call ONLY when every draft passes the QA checklist. Ends the revise loop."""
    tool_context.actions.escalate = True
    return {"status": "approved"}

def queue_post(platform: str, caption: str, media_prompt: str, scheduled_for_iso: str) -> dict:
    """Add a finished post to the publishing queue.

    Args:
        platform: e.g. tiktok, instagram.
        caption: final caption with hashtags.
        media_prompt: description of the video/image to produce.
        scheduled_for_iso: ISO-8601 UTC time to publish.
    """
    status = "approved" if AUTO_APPROVE else "pending"
    pid = store.add_post(platform, caption, media_prompt, scheduled_for_iso, status)
    return {"post_id": pid, "status": status}

def get_recent_metrics() -> dict:
    """Refresh and return performance of recently published posts."""
    rows = []
    for p in store.published_posts():
        m = publisher.fetch_metrics(p["job_id"] or "")
        store.save_metrics(p["id"], m)
        rows.append({"id": p["id"], "platform": p["platform"],
                     "caption": p["caption"][:140], "metrics": m})
    return {"posts": rows}

def save_learning(insight: str) -> dict:
    """Store one concrete, reusable lesson (e.g. 'questions in the first 2s beat statements')."""
    store.add_learning(insight)
    return {"saved": True}
