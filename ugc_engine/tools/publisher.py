"""Upload-Post adapter, aligned to its current official API reference.

Live operations are still protected by DRY_RUN, Settings fallback_test_mode and
ENABLE_LIVE_PUBLISHING. Configure and authorize accounts in Upload-Post itself.
"""
from __future__ import annotations
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
import requests
from .. import store
from ..config import AI_DISCLOSURE, DRY_RUN, UPLOAD_POST_API_KEY, UPLOAD_POST_PROFILE

BASE = "https://api.upload-post.com/api"


class ProviderSubmissionUnknown(RuntimeError):
    """The provider may have accepted a submission but no trackable response arrived."""


def _headers():
    return {"Authorization": f"Apikey {UPLOAD_POST_API_KEY}"}


def live_allowed() -> bool:
    settings = store.get_json_setting("creator", {"fallback_test_mode": True})
    return bool(UPLOAD_POST_API_KEY and UPLOAD_POST_PROFILE and not DRY_RUN
                and not settings.get("fallback_test_mode", True)
                and os.getenv("ENABLE_LIVE_PUBLISHING", "false").lower() == "true")


def get_profile() -> dict:
    """Read the configured Upload-Post profile and its actual connected accounts."""
    if not UPLOAD_POST_API_KEY or not UPLOAD_POST_PROFILE:
        return {"error": "UPLOAD_POST_API_KEY and UPLOAD_POST_PROFILE are required"}
    try:
        response=requests.get(f"{BASE}/uploadposts/users/{UPLOAD_POST_PROFILE}",headers=_headers(),timeout=45)
    except requests.RequestException as exc:
        return {"error": f"Upload-Post profile request failed: {str(exc)[:220]}"}
    if not response.ok:
        return {"error": f"Upload-Post profile {response.status_code}: {response.text[:250]}"}
    try:
        payload=response.json()
    except ValueError:
        return {"error": "Upload-Post returned an unreadable profile response"}
    return payload.get("profile") or payload


def ensure_profile(display_name: str = "UGC Creator") -> dict:
    """Create the configured profile only when it does not already exist."""
    profile=get_profile()
    if not profile.get("error"):
        return profile
    if "404" not in profile.get("error", ""):
        raise RuntimeError(profile["error"])
    response=requests.post(f"{BASE}/uploadposts/users",headers={**_headers(),"Content-Type":"application/json"},
                           json={"username":UPLOAD_POST_PROFILE,"display_name":display_name[:100]},timeout=45)
    if not response.ok and response.status_code != 409:
        raise RuntimeError(f"Could not create Upload-Post profile: {response.status_code} {response.text[:250]}")
    profile=get_profile()
    if profile.get("error"): raise RuntimeError(profile["error"])
    return profile


def generate_connect_url(platforms: list[str], redirect_url: str, display_name: str = "UGC Creator") -> str:
    profile=ensure_profile(display_name)
    body={"username":UPLOAD_POST_PROFILE,"redirect_url":redirect_url,
          "platforms":platforms,"language":"en","connect_title":"Connect your UGC Studio accounts",
          "connect_description":"Authorize the social channels you want this UGC Studio to publish to."}
    response=requests.post(f"{BASE}/uploadposts/users/generate-jwt",headers={**_headers(),"Content-Type":"application/json"},json=body,timeout=45)
    if not response.ok: raise RuntimeError(f"Upload-Post connect link failed: {response.status_code} {response.text[:300]}")
    payload=response.json()
    if not payload.get("access_url"): raise RuntimeError("Upload-Post did not return an access_url")
    return payload["access_url"]


def disconnect_social(platform: str) -> dict:
    response=requests.delete(f"{BASE}/uploadposts/users/social",headers={**_headers(),"Content-Type":"application/json"},
                             json={"profile_username":UPLOAD_POST_PROFILE,"social_platform":platform},timeout=45)
    if not response.ok: raise RuntimeError(f"Upload-Post disconnect failed: {response.status_code} {response.text[:250]}")
    return response.json()


def _assert_platform_connected(platform: str):
    profile=get_profile()
    if profile.get("error"): raise RuntimeError(profile["error"])
    accounts=profile.get("social_accounts") or {}
    account=accounts.get(platform)
    if not account:
        raise RuntimeError(f"No {platform} account is connected to Upload-Post profile {UPLOAD_POST_PROFILE}.")
    if isinstance(account,dict) and account.get("reauth_required"):
        raise RuntimeError(f"The {platform} account needs to be reconnected in Upload-Post before publishing.")


def is_connection_error(message: str) -> bool:
    value=str(message).lower()
    return ("no " in value and " account is connected" in value) or "needs to be reconnected" in value or "profile 404" in value or "profile request failed" in value


def publish_one_post(post: dict, schedule: bool = False) -> dict:
    """Upload one queue item. With schedule=True, provider schedules it at scheduled_for."""
    if not live_allowed():
        raise RuntimeError("Live publishing is locked by DRY_RUN, Settings fallback_test_mode or ENABLE_LIVE_PUBLISHING.")
    settings = store.get_json_setting("creator", {"ai_disclosure": True})
    disclosure = AI_DISCLOSURE if settings.get("ai_disclosure", True) else ""
    caption = str(post.get("caption", ""))
    if disclosure:
        caption = f"{caption}\n\n{disclosure}".strip()
    _assert_platform_connected(post["platform"])
    media_path = post.get("media_path")
    if not media_path or not Path(media_path).is_file():
        raise RuntimeError("Queue item has no accessible local video file")
    data = {
        "user": UPLOAD_POST_PROFILE,
        "title": caption,
        "description": caption,
        "platform[]": [post["platform"]],
        "async_upload": "true",
        "external_id": f"ugc-queue-{post['id']}",
    }
    if disclosure:
        data["is_ai_generated"] = "true"
    if schedule:
        data.pop("async_upload", None)
        scheduled = post.get("scheduled_for")
        if not scheduled:
            raise RuntimeError("Choose a future preferred publish time before scheduling")
        dt = datetime.fromisoformat(str(scheduled).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        now_utc=datetime.now(timezone.utc)
        if dt <= now_utc:
            raise ValueError("The scheduled publish time must be in the future")
        if dt > now_utc + timedelta(days=365):
            raise ValueError("Upload-Post scheduling supports dates up to 365 days ahead")
        data["scheduled_date"] = dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    attempt=store.increment_publish_attempt(post["id"])
    data["external_id"]=f"ugc-queue-{post['id']}-{attempt}"
    request_headers = {**_headers(), "Idempotency-Key": f"ugc-queue-{post['id']}-{attempt}"}
    try:
        with open(media_path, "rb") as f:
            response = requests.post(f"{BASE}/upload", headers=request_headers, data=data,
                                     files={"video": f}, timeout=900)
    except requests.RequestException as exc:
        raise ProviderSubmissionUnknown(f"Upload-Post submission status is unknown after a network error. Check the provider dashboard before resolving or retrying. ({str(exc)[:180]})") from exc
    if not response.ok:
        if response.status_code >= 500:
            raise ProviderSubmissionUnknown(f"Upload-Post returned server error {response.status_code}; provider acceptance is uncertain. Check the provider dashboard before retrying.")
        raise RuntimeError(f"Upload-Post rejected the request ({response.status_code}): {response.text[:400]}")
    try:
        payload = response.json()
    except Exception as exc:
        raise ProviderSubmissionUnknown("Upload-Post accepted the request but returned an unreadable response. Check the provider dashboard before retrying.") from exc
    provider_id_type = "job_id" if schedule else ("request_id" if payload.get("request_id") else "job_id")
    provider_id = str(payload.get(provider_id_type) or payload.get("request_id") or payload.get("job_id") or "")
    if not provider_id:
        raise ProviderSubmissionUnknown(f"Upload-Post returned no trackable request_id/job_id. Check the provider dashboard before retrying.")
    return {"provider_id": provider_id, "provider_id_type": provider_id_type,
            "publish_attempt":attempt,"scheduled": schedule, "response": payload}


def fetch_status(provider_id: str, id_type: str = "request_id") -> dict:
    if not UPLOAD_POST_API_KEY:
        return {"error": "UPLOAD_POST_API_KEY is not configured"}
    param = "job_id" if id_type == "job_id" else "request_id"
    try:
        response = requests.get(f"{BASE}/uploadposts/status", headers=_headers(), params={param: provider_id}, timeout=60)
        if not response.ok:
            return {"error": f"Upload-Post status {response.status_code}: {response.text[:250]}"}
        return response.json()
    except (requests.RequestException, ValueError) as exc:
        return {"error": f"Upload-Post status request failed: {str(exc)[:220]}"}


def fetch_metrics(request_id: str) -> dict:
    """Fetch actual post-level metrics; this is not the upload-status endpoint."""
    if not UPLOAD_POST_API_KEY or not request_id:
        return {"error": "A provider request_id and UPLOAD_POST_API_KEY are required"}
    try:
        response = requests.get(f"{BASE}/uploadposts/post-analytics/{request_id}", headers=_headers(), timeout=60)
        if not response.ok:
            return {"error": f"Post analytics {response.status_code}: {response.text[:250]}"}
        return response.json()
    except (requests.RequestException, ValueError) as exc:
        return {"error": f"Post analytics request failed: {str(exc)[:220]}"}


def fetch_profile_analytics(platforms: list[str] | None = None, days: int = 30) -> dict:
    """Fetch live account-level analytics for the configured Upload-Post profile."""
    if not UPLOAD_POST_API_KEY or not UPLOAD_POST_PROFILE:
        return {"error": "UPLOAD_POST_API_KEY and UPLOAD_POST_PROFILE are required"}
    supported = {"instagram", "tiktok", "linkedin", "facebook", "x", "youtube", "threads", "pinterest", "reddit", "bluesky", "google_business"}
    chosen = [p for p in (platforms or []) if p in supported]
    if not chosen:
        return {"error": "No supported analytics platforms are configured"}
    params={"platforms": ",".join(chosen), "days": max(1, min(365, int(days)))}
    warnings=[]
    facebook_page_id=os.getenv("UPLOAD_POST_FACEBOOK_PAGE_ID","").strip()
    if "facebook" in chosen:
        if facebook_page_id: params["page_id"]=facebook_page_id
        else:
            chosen.remove("facebook");params["platforms"]=",".join(chosen)
            warnings.append("Facebook analytics skipped: set UPLOAD_POST_FACEBOOK_PAGE_ID in .env.")
    linkedin_page_urn=os.getenv("UPLOAD_POST_LINKEDIN_PAGE_URN","").strip()
    if "linkedin" in chosen and linkedin_page_urn: params["page_urn"]=linkedin_page_urn
    if not chosen: return {"error":"No analytics platforms remain after checking required page identifiers.","warnings":warnings}
    try:
        response = requests.get(f"{BASE}/analytics/{UPLOAD_POST_PROFILE}", headers=_headers(),params=params, timeout=90)
        if not response.ok:
            return {"error": f"Profile analytics {response.status_code}: {response.text[:300]}","warnings":warnings}
        payload=response.json()
    except (requests.RequestException, ValueError) as exc:
        return {"error": f"Profile analytics request failed: {str(exc)[:220]}","warnings":warnings}
    if warnings: payload["warnings"]=warnings
    return payload


def publish_due() -> list[dict]:
    """Manually process approved posts whose local queue time has arrived."""
    if not live_allowed():
        return [{"error": "Live publishing is locked by DRY_RUN, Settings fallback_test_mode or ENABLE_LIVE_PUBLISHING."}]
    out=[]
    for post in store.due_posts():
        if not store.claim_post_for_submission(post["id"]):
            continue
        try:
            result=publish_one_post(post, schedule=False)
            store.set_status(post["id"], "processing", job_id=result["provider_id"], provider_id_type=result["provider_id_type"])
            out.append({"id":post["id"],**result})
        except ProviderSubmissionUnknown as exc:
            store.set_status(post["id"],"unknown",error=str(exc)[:300])
            out.append({"id":post["id"],"status":"unknown","error":str(exc)[:200]})
        except Exception as exc:
            if is_connection_error(str(exc)):
                store.set_status(post["id"],"approved",error=str(exc)[:300])
            else:
                store.set_status(post["id"],"failed",error=str(exc)[:300])
            out.append({"id":post["id"],"error":str(exc)[:200]})
    return out
