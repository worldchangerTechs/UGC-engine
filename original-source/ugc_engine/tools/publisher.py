"""Posting + analytics through Upload-Post.
NOTE: endpoints/field names are written from memory. Check them against
https://docs.upload-post.com before turning DRY_RUN off."""
import requests
from .. import store
from ..config import (AI_DISCLOSURE, DRY_RUN, UPLOAD_POST_API_KEY, UPLOAD_POST_PROFILE)

BASE = "https://api.upload-post.com/api"
HEADERS = lambda: {"Authorization": f"Apikey {UPLOAD_POST_API_KEY}"}

def _publish_one(post: dict) -> str:
    caption = f"{post['caption']}\n\n{AI_DISCLOSURE}"
    data = {"user": UPLOAD_POST_PROFILE, "title": caption, "platform[]": [post["platform"]]}
    if post.get("media_url"):
        data["video"] = post["media_url"]
        url = f"{BASE}/upload"
    else:
        url = f"{BASE}/upload_text"
    r = requests.post(url, headers=HEADERS(), data=data, timeout=120)
    r.raise_for_status()
    j = r.json()
    return str(j.get("job_id") or j.get("request_id") or "")

def publish_due() -> list[dict]:
    """Publish approved posts whose scheduled time has arrived."""
    out = []
    for p in store.due_posts():
        if DRY_RUN:
            store.set_status(p["id"], "published", job_id="dry-run")
            out.append({"id": p["id"], "dry_run": True})
            continue
        try:
            job = _publish_one(p)
            store.set_status(p["id"], "published", job_id=job)
            out.append({"id": p["id"], "job_id": job})
        except Exception as e:  # keep the loop alive; record the failure
            store.set_status(p["id"], "failed", error=str(e)[:300])
            out.append({"id": p["id"], "error": str(e)[:200]})
    return out

def fetch_metrics(job_id: str) -> dict:
    if DRY_RUN or job_id == "dry-run":
        return {"views": 0, "likes": 0, "comments": 0, "note": "dry run"}
    r = requests.get(f"{BASE}/uploadposts/status", headers=HEADERS(),
                     params={"job_id": job_id}, timeout=60)
    return r.json() if r.ok else {"error": r.text[:200]}
