"""Local-time Autopilot scheduler. Generates drafts only; it never publishes."""
from __future__ import annotations

import os
import shutil
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import config, store, studio

DEFAULT_TIMEZONE = "Africa/Nairobi"
_POLL_SECONDS = 15
_lock = threading.Lock()
_started = False
_last_error = ""


def _timezone_name() -> str:
    return __import__("os").getenv("AUTOPILOT_TIMEZONE", DEFAULT_TIMEZONE)


def _local_now() -> datetime:
    try:
        return datetime.now(ZoneInfo(_timezone_name()))
    except (ZoneInfoNotFoundError, ValueError):
        return datetime.now().astimezone()


def _slots(cfg: dict) -> list[str]:
    values = cfg.get("schedule_slots") or ["09:00", "17:00"]
    valid = []
    for value in values:
        try:
            datetime.strptime(value, "%H:%M")
            if value not in valid:
                valid.append(value)
        except (TypeError, ValueError):
            continue
    return sorted(valid)



def _run_slot(cfg: dict, slot: str, local: datetime) -> None:
    """Create one scheduled video job. Failures are recorded and not retried in a tight loop."""
    run_key = f"{local.date().isoformat()}:{slot}"
    if store.autopilot_run_exists(run_key):
        return

    # Reserve the slot before calling external AI services so restarts cannot duplicate it.
    run_id = store.create_autopilot_run(run_key, slot)
    if not run_id:
        return
    creator_cfg = store.get_json_setting("creator", {"max_daily_posts": 3})
    daily_cap = min(studio.PER_DAY, int(creator_cfg.get("max_daily_posts", 3)))
    niche = (cfg.get("niche") or config.NICHE).strip()
    platforms = [p for p in (cfg.get("platforms") or config.PLATFORMS) if p in studio.ALLOWED] or ["tiktok"]
    if not shutil.which("ffmpeg"):
        store.update_autopilot_run(run_id,status="skipped",error="FFmpeg is not installed on the server PATH.")
        return
    if not os.getenv("GOOGLE_API_KEY") or not os.getenv("FIRECRAWL_API_KEY") or (cfg.get("provider")=="hailuo" and not os.getenv("FAL_KEY")):
        store.update_autopilot_run(run_id,status="failed",error="Configure Google, Firecrawl and the selected video provider credentials.")
        return
    job_id = "ap" + uuid.uuid4().hex[:8]
    if not store.reserve_render(job_id, daily_cap):
        store.update_autopilot_run(run_id, status="skipped", error=f"Daily video limit ({daily_cap}) reached.")
        return
    try:
        # Draft generation must not depend on connected social accounts.
        idea = studio.pick_idea(niche=niche)
        if not idea or not idea.strip():
            raise RuntimeError("Trend research returned an empty idea")
        provider = cfg.get("provider", "veo")
        if provider == "hailuo" and not __import__("os").getenv("FAL_KEY"):
            raise RuntimeError("Configure GOOGLE_API_KEY or FAL_KEY before enabling Autopilot")
        creator_settings = store.get_json_setting("creator", {"brand_voice": "Friendly and direct", "persona_prompt": ""})
        job = {
            "id": job_id,
            "idea": idea.strip(),
            "auto_post": False,
            "provider": provider,
            "platforms": platforms,
            "status": "queued",
            "log": [f"Autopilot scheduled run: {run_key}"],
            "source": "autopilot",
            "autopilot_run_id": run_id,
            "quality_threshold": int(cfg.get("quality_threshold", 75)),
            "persona": "\n".join([creator_settings.get("brand_voice", ""), creator_settings.get("persona_prompt", ""), "Niche: " + niche, "Creator learnings:\n" + store.get_learnings(8)]),
            "created_at": store.now(),
        }
        from .api import JOBS  # late import avoids an API/scheduler import cycle
        JOBS[job_id] = job
        store.update_autopilot_run(run_id, status="running", job_id=job_id, idea=idea.strip())
        threading.Thread(target=studio.run_job, args=(job,), daemon=True).start()
        # A watcher records the terminal state without blocking the scheduler loop.
        threading.Thread(target=_watch_job, args=(run_id, job), daemon=True).start()
    except Exception as exc:
        store.finish_render(job_id, False)
        store.update_autopilot_run(run_id, status="failed", error=str(exc)[:400])


def _watch_job(run_id: int, job: dict) -> None:
    while job.get("status") not in ("ready", "posted", "failed", "rejected", "interrupted"):
        time.sleep(5)
    store.update_autopilot_run(
        run_id, status=job.get("status", "failed"), score=job.get("score"),
        revisions=max(0, len(job.get("history") or []) - 1), error=job.get("error", ""),
    )


def scheduler_loop() -> None:
    global _last_error
    while True:
        try:
            cfg = store.get_autopilot({})
            if cfg.get("enabled"):
                local = _local_now()
                today_count = store.autopilot_successful_runs_today(local.date().isoformat())
                creator_cfg = store.get_json_setting("creator", {"max_daily_posts": 3})
                target = max(1, min(5, int(cfg.get("daily_target", 2)), int(creator_cfg.get("max_daily_posts", 3))))
                if today_count < target:
                    due = [slot for slot in _slots(cfg) if slot <= local.strftime("%H:%M")]
                    for slot in due:
                        if today_count >= target:
                            break
                        if not store.autopilot_run_exists(f"{local.date().isoformat()}:{slot}"):
                            _run_slot(cfg, slot, local)
                            today_count = store.autopilot_successful_runs_today(local.date().isoformat())
            _last_error = ""
        except Exception as exc:
            _last_error = str(exc)[:400]
        time.sleep(_POLL_SECONDS)


def start_scheduler() -> None:
    global _started
    with _lock:
        if _started:
            return
        thread = threading.Thread(target=scheduler_loop, name="ugc-autopilot", daemon=True)
        thread.start()
        _started = True


def status() -> dict:
    cfg = store.get_autopilot({"enabled": False, "daily_target": 2, "schedule_slots": ["09:00", "17:00"]})
    local = _local_now()
    runs = store.list_autopilot_runs(limit=200)
    today_count=store.autopilot_successful_runs_today(local.date().isoformat())
    now_utc=datetime.now(timezone.utc)
    week_runs=[]
    for run in runs:
        try:
            created=datetime.fromisoformat(str(run.get("created_at")).replace("Z","+00:00"))
            if created.tzinfo is None: created=created.replace(tzinfo=timezone.utc)
            if created>=now_utc-timedelta(days=7): week_runs.append(run)
        except Exception:
            continue
    scores=[float(r["score"]) for r in week_runs if r.get("score") is not None]
    remaining=max(0,int(cfg.get("daily_target",2))-today_count)
    upcoming=[]
    if remaining:
        for day_offset in (0,1):
            day=local.date()+timedelta(days=day_offset)
            for slot in _slots(cfg):
                try:
                    slot_time=datetime.strptime(slot,"%H:%M").time()
                    planned=datetime.combine(day,slot_time,tzinfo=local.tzinfo)
                except Exception:
                    continue
                if planned<=local: continue
                run_key=f"{day.isoformat()}:{slot}"
                if store.autopilot_run_exists(run_key): continue
                upcoming.append({"slot":slot,"scheduled_at":planned.isoformat(),"status":"scheduled" if cfg.get("enabled") else "paused"})
                if len(upcoming)>=remaining: break
            if len(upcoming)>=remaining: break
    return {
        "enabled":bool(cfg.get("enabled")),
        "scheduler_running":bool(_started),
        "timezone":_timezone_name(),
        "local_time":local.isoformat(),
        "runs_today":today_count,
        "daily_target":int(cfg.get("daily_target",2)),
        "weekly_output":sum(1 for r in week_runs if r.get("status") in {"ready","posted"}),
        "average_score":round(sum(scores)/len(scores),1) if scores else None,
        "upcoming_slots":upcoming,
        "last_error":_last_error,
        "recent_runs":runs[:12],
    }


def run_manual(cfg: dict) -> dict:
    """Trigger a single draft run immediately from the UI."""
    local = _local_now()
    platforms = [p for p in (cfg.get("platforms") or config.PLATFORMS) if p in studio.ALLOWED] or ["tiktok"]
    # Manual Autopilot also creates a draft; publishing connections are optional.
    slot = "manual-" + local.strftime("%H%M%S")
    run_key = f"{local.date().isoformat()}:{slot}"
    run_id = store.create_autopilot_run(run_key, slot)
    if not run_id:
        raise RuntimeError("Could not reserve a manual run")
    niche = (cfg.get("niche") or config.NICHE).strip()
    provider = cfg.get("provider", "veo")
    job_id = "ap" + uuid.uuid4().hex[:8]
    creator_cfg = store.get_json_setting("creator", {"max_daily_posts": 3})
    daily_cap = min(studio.PER_DAY, int(creator_cfg.get("max_daily_posts", 3)))
    if not store.reserve_render(job_id, daily_cap):
        store.update_autopilot_run(run_id,status="skipped",error=f"Daily video limit ({daily_cap}) reached.")
        raise RuntimeError(f"Daily video limit ({daily_cap}) reached.")
    try:
        idea = studio.pick_idea(niche=niche)
    except Exception as exc:
        store.finish_render(job_id, False)
        store.update_autopilot_run(run_id,status="failed",error=str(exc)[:400])
        raise
    creator_settings = store.get_json_setting("creator", {"brand_voice": "Friendly and direct", "persona_prompt": ""})
    job = {"id":job_id,"kind":"video","idea":idea,"auto_post":False,"provider":provider,
           "platforms":platforms,"status":"queued","log":["Manual Autopilot run"],
           "source":"autopilot-manual","autopilot_run_id":run_id,"quality_threshold":int(cfg.get("quality_threshold",75)),
           "persona":"\n".join([creator_settings.get("brand_voice", ""),creator_settings.get("persona_prompt", ""),"Niche: "+niche,"Creator learnings:\n"+store.get_learnings(8)]),
           "created_at":store.now()}
    from .api import JOBS
    JOBS[job_id]=job; store.save_job(job,"video")
    store.update_autopilot_run(run_id,status="running",job_id=job_id,idea=idea)
    threading.Thread(target=studio.run_job,args=(job,),daemon=True).start()
    threading.Thread(target=_watch_job,args=(run_id,job),daemon=True).start()
    return {"id":job_id,"run_id":run_id,"status":"queued","idea":idea}
