"""FastAPI surface for the UGC Studio. All mutation routes require APP_TOKEN."""
from __future__ import annotations
import mimetypes, os, threading, uuid
from pathlib import Path
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from . import config, photos, store, studio

TOKEN = os.getenv("APP_TOKEN", "")
JOBS: dict[str, dict] = {}
app = FastAPI(title="UGC Engine API", version="4.0.0")


def auth(x_token: str = Header("")):
    if not TOKEN:
        raise HTTPException(503, "APP_TOKEN is not configured. Set it in your server environment and restart.")
    if x_token != TOKEN:
        raise HTTPException(401, "Bad or missing token")


def _public(job: dict):
    return {k: v for k, v in job.items() if k not in ("video", "source_video", "source_videos", "background_image", "dir") } | {
        "has_video": bool(job.get("video") and Path(job["video"]).is_file()),
        "has_photos": bool(job.get("dir") and Path(job["dir"]).is_dir()),
    }


def _public_post(post: dict):
    out=dict(post)
    media_path=out.pop("media_path", "")
    out["has_media"]=bool(media_path and Path(media_path).is_file())
    return out


def _get_job(jid: str):
    job = JOBS.get(jid) or store.get_job(jid)
    if not job:
        raise HTTPException(404, "Job not found")
    JOBS[jid] = job
    return job


def _safe_media_path(job: dict, key: str):
    raw = job.get(key)
    if not raw:
        raise HTTPException(404, "Media is not available for this job")
    p = Path(raw).resolve()
    if not p.is_file():
        raise HTTPException(404, "Media file is missing from disk")
    return p


class JobIn(BaseModel):
    idea: str = Field(min_length=1, max_length=3000)
    auto_post: bool = False
    provider: str = "veo"
    platforms: list[str] = Field(default_factory=lambda: ["tiktok"])
    quality_threshold: int | None = Field(default=None, ge=0, le=100)
    voice: str = "en-US-JennyNeural"
    voice_rate: str = "+0%"
    voice_pitch: str = "+0Hz"
    presenter: str = "friendly_creator"

    @field_validator("presenter")
    @classmethod
    def valid_presenter(cls, value):
        if value not in studio.PRESENTER_PROFILES: raise ValueError("Unsupported presenter profile")
        return value

    @field_validator("voice")
    @classmethod
    def valid_voice(cls, value):
        allowed={"en-US-JennyNeural","en-US-AriaNeural","en-US-GuyNeural","en-GB-SoniaNeural","en-GB-RyanNeural","en-AU-NatashaNeural","sw-KE-RafikiNeural","sw-TZ-RehemaNeural"}
        if value not in allowed: raise ValueError("Unsupported narration voice")
        return value

    @field_validator("voice_rate")
    @classmethod
    def valid_voice_rate(cls, value):
        if not __import__("re").fullmatch(r"[+-]?(?:[0-9]|[1-9][0-9])%", value): raise ValueError("Voice rate must look like +0% or -10%")
        return value

    @field_validator("voice_pitch")
    @classmethod
    def valid_voice_pitch(cls, value):
        if not __import__("re").fullmatch(r"[+-]?(?:[0-9]|[1-9][0-9])Hz", value): raise ValueError("Voice pitch must look like +0Hz or -5Hz")
        return value

    @field_validator("idea")
    @classmethod
    def clean_idea(cls, value):
        if not value.strip(): raise ValueError("Idea cannot be empty")
        return value.strip()


class EditPlanIn(BaseModel):
    segments: list[dict] = Field(min_length=1, max_length=8)
    hook: str = Field(default="", max_length=90)
    cta: str = Field(default="", max_length=70)
    color_preset: str = "natural"
    export_preset: str = "vertical_1080"
    transition: str = "fade"

    @field_validator("color_preset")
    @classmethod
    def valid_color(cls, value):
        if value not in {"natural", "bright", "warm", "cinematic"}: raise ValueError("Unsupported color preset")
        return value

    @field_validator("export_preset")
    @classmethod
    def valid_export(cls, value):
        if value not in {"vertical_1080", "vertical_720", "square_1080", "landscape_1080"}: raise ValueError("Unsupported export preset")
        return value

    @field_validator("transition")
    @classmethod
    def valid_transition(cls, value):
        if value not in {"cut", "fade"}: raise ValueError("Transition must be cut or fade")
        return value


class PhotoIn(BaseModel):
    idea: str = Field(min_length=1, max_length=3000)
    shots: int = Field(default=6, ge=3, le=8)
    refine: bool = True


class SettingsIn(BaseModel):
    creator_name: str = ""
    handle: str = ""
    notification_email: str = ""
    niche: str = "general"
    brand_voice: str = "Friendly and direct"
    persona_prompt: str = ""
    score_threshold: int = Field(default=82, ge=50, le=95)
    ai_disclosure: bool = True
    require_manual_approval: bool = True
    fallback_test_mode: bool = True
    max_daily_posts: int = Field(default=3, ge=1, le=10)
    auto_delete_raw: bool = False
    allow_auto_publish: bool = False


class ConnectIn(BaseModel):
    platforms: list[str] = Field(min_length=1)


class AutopilotIn(BaseModel):
    enabled: bool = False
    daily_target: int = Field(default=2, ge=1, le=5)
    quality_threshold: int = Field(default=75, ge=50, le=95)
    niche: str = "general"
    provider: str = "veo"
    platforms: list[str] = Field(default_factory=lambda: list(config.PLATFORMS))
    schedule_slots: list[str] = Field(default_factory=lambda: ["09:00", "17:00"])
    auto_publish: bool = False


class QueueIn(BaseModel):
    job_id: str
    platforms: list[str] = Field(min_length=1)
    scheduled_for: str | None = None
    caption_override: str | None = None

    @field_validator("scheduled_for")
    @classmethod
    def normalize_schedule(cls, value):
        if not value: return value
        from datetime import datetime, timezone
        try: dt=datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError: raise ValueError("scheduled_for must be an ISO-8601 date/time")
        if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
        dt = dt.astimezone(timezone.utc)
        if dt <= datetime.now(timezone.utc): raise ValueError("scheduled_for must be in the future")
        return dt.isoformat(timespec="seconds")


class ResolveUnknownIn(BaseModel):
    resolution: str


class QueueUpdate(BaseModel):
    status: str
    scheduled_for: str | None = None
    caption: str | None = None

    @field_validator("scheduled_for")
    @classmethod
    def normalize_schedule(cls, value):
        if not value: return value
        from datetime import datetime, timezone
        try: dt=datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError: raise ValueError("scheduled_for must be an ISO-8601 date/time")
        if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
        dt = dt.astimezone(timezone.utc)
        if dt <= datetime.now(timezone.utc): raise ValueError("scheduled_for must be in the future")
        return dt.isoformat(timespec="seconds")


DEFAULT_SETTINGS = {
    "creator_name": "", "handle": "", "notification_email": "", "niche": "general",
    "brand_voice": "Friendly and direct", "persona_prompt": "", "score_threshold": 82,
    "ai_disclosure": True, "require_manual_approval": True, "fallback_test_mode": True,
    "max_daily_posts": 3, "auto_delete_raw": False, "allow_auto_publish": False,
}
DEFAULT_AUTOPILOT = {
    "enabled": False, "daily_target": 2, "quality_threshold": 75,
    "niche": "general", "provider": "veo", "platforms": list(config.PLATFORMS), "schedule_slots": ["09:00", "17:00"], "auto_publish": False,
}
ALLOWED_QUEUE_STATES = {"pending", "approved", "rejected"}


def _platforms(values):
    valid = [x.lower() for x in values if x.lower() in studio.ALLOWED]
    if not valid: raise HTTPException(400, "Choose at least one supported platform")
    return list(dict.fromkeys(valid))


def _require_ffmpeg():
    import shutil
    if not shutil.which("ffmpeg"):
        raise HTTPException(409,"FFmpeg was not found on the server PATH. Install FFmpeg and restart the UGC Engine before generating or editing videos.")


def _require_ffprobe():
    import shutil
    if not shutil.which("ffprobe"):
        raise HTTPException(409,"ffprobe was not found on the server PATH. Install the complete FFmpeg package (including ffprobe) before AI footage editing.")


def _ffmpeg_has_filter(name: str) -> bool:
    import shutil, subprocess
    binary=shutil.which("ffmpeg")
    if not binary: return False
    try:
        result=subprocess.run([binary,"-hide_banner","-filters"],capture_output=True,text=True,timeout=10)
        return result.returncode==0 and name in result.stdout
    except Exception: return False


def _daily_video_cap() -> int:
    settings = store.get_json_setting("creator", DEFAULT_SETTINGS)
    return max(1, min(int(studio.PER_DAY), int(settings.get("max_daily_posts", 3))))


def _daily_photo_cap() -> int:
    try: return max(1, min(100, int(os.getenv("PHOTOSETS_PER_DAY", "5"))))
    except (TypeError, ValueError): return 5


@app.get("/api/health")
def health():
    import shutil
    db_ok = True
    try:
        store.list_jobs(1)
    except Exception:
        db_ok = False
    return {"ok": db_ok, "app": "ugc-engine", "version": app.version,
            "auth_required": bool(TOKEN), "database": "ok" if db_ok else "error",
            "ffmpeg": bool(shutil.which("ffmpeg")), "ffprobe": bool(shutil.which("ffprobe"))}


@app.get("/api/readiness", dependencies=[Depends(auth)])
def readiness():
    """Operational readiness checklist; validates local configuration, not provider billing or permissions."""
    import shutil
    from .tools.publisher import live_allowed
    settings = store.get_json_setting("creator", DEFAULT_SETTINGS)
    autopilot_cfg = store.get_autopilot(DEFAULT_AUTOPILOT)
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    try:
        ZoneInfo(os.getenv("AUTOPILOT_TIMEZONE", "Africa/Nairobi")); timezone_ok = True
    except (ZoneInfoNotFoundError, ValueError):
        timezone_ok = False
    checks = {
        "app_token": bool(TOKEN and TOKEN != "change-me" and len(TOKEN) >= 32),
        "timezone": timezone_ok,
        "google_api_key": bool(os.getenv("GOOGLE_API_KEY")),
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "ffprobe": bool(shutil.which("ffprobe")),
        "firecrawl_api_key": bool(config.FIRECRAWL_API_KEY),
        "fal_key": bool(os.getenv("FAL_KEY")),
        "upload_post_credentials": bool(config.UPLOAD_POST_API_KEY and config.UPLOAD_POST_PROFILE),
        "database": True,
        "output_directory_writable": os.access(studio.OUT, os.W_OK),
        "live_publishing_enabled": live_allowed(),
        "edge_tts": bool(__import__("importlib.util").util.find_spec("edge_tts")),
        "faster_whisper": bool(__import__("importlib.util").util.find_spec("faster_whisper")),
        "opencv": bool(__import__("importlib.util").util.find_spec("cv2")),
        "rembg": bool(__import__("importlib.util").util.find_spec("rembg")),
        "ffmpeg_subtitles_filter": _ffmpeg_has_filter("subtitles"),
    }
    try:
        store.list_jobs(1)
    except Exception:
        checks["database"] = False
    required_for_core = ("app_token", "timezone", "google_api_key", "ffmpeg", "database", "output_directory_writable")
    blockers = [name for name in required_for_core if not checks[name]]
    optional = [name for name in ("firecrawl_api_key", "upload_post_credentials") if not checks[name]]
    if autopilot_cfg.get("enabled") and not checks["firecrawl_api_key"]:
        blockers.append("firecrawl_api_key")
    if autopilot_cfg.get("enabled") and autopilot_cfg.get("provider") == "hailuo" and not checks["fal_key"]:
        blockers.append("fal_key")
    live_intent = (not config.DRY_RUN and not settings.get("fallback_test_mode", True)
                   and os.getenv("ENABLE_LIVE_PUBLISHING", "false").lower() == "true")
    if live_intent and not checks["upload_post_credentials"]:
        blockers.append("upload_post_credentials")
    return {"ready_for_core_generation": not blockers,
            "ready_for_footage_editing": bool(checks["google_api_key"] and checks["ffmpeg"] and checks["ffprobe"] and checks["output_directory_writable"]),
            "checks": checks, "blockers": list(dict.fromkeys(blockers)), "optional_setup": optional,
            "note": "A passing local check does not verify provider key validity, API quota, billing, model access, OAuth scopes or social publishing permissions."}


@app.get("/api/config", dependencies=[Depends(auth)])
def cfg():
    from .tools.publisher import live_allowed
    providers = []
    if os.getenv("GOOGLE_API_KEY"):
        providers.append("veo")
        if os.getenv("FAL_KEY"): providers.append("hailuo")
    import shutil
    disk=shutil.disk_usage(studio.OUT)
    return {
        "ffmpeg_available": bool(shutil.which("ffmpeg")),
        "ffprobe_available": bool(shutil.which("ffprobe")),
        "storage_free_gb": round(disk.free/(1024**3),1),
        "storage_total_gb": round(disk.total/(1024**3),1),
        "dry_run": config.DRY_RUN or store.get_json_setting("creator", DEFAULT_SETTINGS).get("fallback_test_mode", True),
        "live_publishing_enabled": live_allowed(),
        "target": studio.TARGET, "per_day": min(studio.PER_DAY, int(store.get_json_setting("creator", DEFAULT_SETTINGS).get("max_daily_posts", 3))),
        "server_video_cap": studio.PER_DAY,
        "left_today": max(0, min(studio.PER_DAY, int(store.get_json_setting("creator", DEFAULT_SETTINGS).get("max_daily_posts", 3))) - store.renders_today()),
        "sets_left": max(0, _daily_photo_cap() - store.sets_today()),
        "providers": providers, "platforms": [p for p in config.PLATFORMS if p in studio.ALLOWED], "supported_platforms": studio.ALLOWED,
        "capabilities": {"video_generation": bool(providers), "photo_generation": bool(os.getenv("GOOGLE_API_KEY")),
                         "footage_ai_editing": bool(os.getenv("GOOGLE_API_KEY") and shutil.which("ffmpeg") and shutil.which("ffprobe")),
                         "multi_clip_upload": True,
                         "presenter_profiles": True,
                         "scene_consistency_prompting": True,
                         "product_specific_prompting": True,
                         "voiceover": bool(__import__("importlib.util").util.find_spec("edge_tts") and os.getenv("UGC_VOICEOVER_ENABLED", "true").lower() in {"1","true","yes","on"}),
                         "whisper_transcription": bool(__import__("importlib.util").util.find_spec("faster_whisper")),
                         "background_replacement": bool(__import__("importlib.util").util.find_spec("rembg") and __import__("importlib.util").util.find_spec("cv2")),
                         "face_tracking": bool(__import__("importlib.util").util.find_spec("cv2") and os.getenv("UGC_SMART_REFRAME", "false").lower() in {"1","true","yes","on"}),
                         "product_tracking": False,
                         "lighting_enhancement": True,
                         "clip_transitions": True,
                         "sound_effect_generation": False,
                         "timed_subtitles": _ffmpeg_has_filter("subtitles"),
                         "timeline_revision": True,
                         "export_presets": True,
                         "trend_research": bool(config.FIRECRAWL_API_KEY),
                         "publisher_configured": bool(config.UPLOAD_POST_API_KEY and config.UPLOAD_POST_PROFILE),
                         "live_publishing_enabled": live_allowed(),
                         "fal_video": bool(os.getenv("FAL_KEY")),
                         "email_notifications": bool(os.getenv("SMTP_HOST"))}
    }


@app.post("/api/plan", dependencies=[Depends(auth)])
def create_plan(body: JobIn):
    """Generate and score a script/plan without rendering a video."""
    if not os.getenv("GOOGLE_API_KEY"):
        raise HTTPException(409, "GOOGLE_API_KEY is required for script generation and scoring.")
    try:
        settings=store.get_json_setting("creator",DEFAULT_SETTINGS)
        persona="\n".join([settings.get("brand_voice", ""),settings.get("persona_prompt", ""),"Niche: "+settings.get("niche", "general"),"Creator learnings:\n"+store.get_learnings(8)])
        result = studio.make_plan(body.idea, lambda _m: None, persona, body.presenter)
        return result
    except Exception as exc:
        raise HTTPException(502, f"Script generation failed: {str(exc)[:300]}")


@app.post("/api/jobs", dependencies=[Depends(auth)])
def create(body: JobIn):
    if body.provider not in ("veo", "hailuo"): raise HTTPException(400, "Unknown video provider")
    if not os.getenv("GOOGLE_API_KEY"): raise HTTPException(409, "GOOGLE_API_KEY is required for script generation and scoring.")
    if body.provider == "hailuo" and not os.getenv("FAL_KEY"): raise HTTPException(409, "FAL_KEY is not configured")
    _require_ffmpeg()
    settings = store.get_json_setting("creator", DEFAULT_SETTINGS)
    daily_cap = _daily_video_cap()
    chosen_platforms = _platforms(body.platforms)
    if body.auto_post: raise HTTPException(400, "Direct auto-post is disabled. Generate a draft, review it, then use the publishing queue.")
    jid = uuid.uuid4().hex[:10]
    if not store.reserve_render(jid, daily_cap): raise HTTPException(429, f"Daily video limit of {daily_cap} reached (configured local day).")
    job = {"id": jid, "kind": "video", "idea": body.idea, "auto_post": False,
           "provider": body.provider, "platforms": chosen_platforms,
           "quality_threshold": body.quality_threshold if body.quality_threshold is not None else settings.get("score_threshold", 82),
           "persona": "\n".join([settings.get("brand_voice", ""),settings.get("persona_prompt", ""),"Niche: "+settings.get("niche", "general"),"Creator learnings:\n"+store.get_learnings(8)]),
           "status": "queued", "log": [], "voice_settings": {"voice": body.voice, "rate": body.voice_rate, "pitch": body.voice_pitch}, "presenter": body.presenter, "created_at": store.now(), "source": "manual"}
    JOBS[jid] = job; store.save_job(job, "video")
    threading.Thread(target=studio.run_job, args=(job,), daemon=True, name=f"ugc-video-{jid}").start()
    return {"id": jid, "status": "queued"}


@app.post("/api/jobs/upload", dependencies=[Depends(auth)])
async def upload(idea: str = Form(""), platforms: str = Form("tiktok,instagram"),
                 files: list[UploadFile] = File(default=[]), file: UploadFile | None = File(default=None),
                 background_file: UploadFile | None = File(default=None),
                 presenter: str = Form("friendly_creator"), color_preset: str = Form("natural"),
                 export_preset: str = Form("vertical_1080"), transition: str = Form("fade"),
                 burn_subtitles: bool = Form(True), add_voiceover: bool = Form(False),
                 voice: str = Form("en-US-JennyNeural"), voice_rate: str = Form("+0%"), voice_pitch: str = Form("+0Hz")):
    if not os.getenv("GOOGLE_API_KEY"): raise HTTPException(409, "GOOGLE_API_KEY is required for AI footage analysis and captions.")
    _require_ffmpeg(); _require_ffprobe()
    uploads = list(files or [])
    if file is not None: uploads.insert(0, file)
    uploads = [item for item in uploads if item and item.filename]
    if not uploads: raise HTTPException(400, "Choose at least one video clip.")
    if background_file and not (__import__("importlib.util").util.find_spec("rembg") and __import__("importlib.util").util.find_spec("cv2")):
        raise HTTPException(409, "Background replacement requires the optional AI visual extras. Install requirements-ai-visuals.txt and restart.")
    if len(uploads) > 12: raise HTTPException(413, "Upload up to 12 clips per edit.")
    if presenter not in studio.PRESENTER_PROFILES: raise HTTPException(400, "Choose a supported presenter profile.")
    if color_preset not in {"natural", "bright", "warm", "cinematic"}: raise HTTPException(400, "Unsupported color preset.")
    if export_preset not in {"vertical_1080", "vertical_720", "square_1080", "landscape_1080"}: raise HTTPException(400, "Unsupported export preset.")
    if transition not in {"cut", "fade"}: raise HTTPException(400, "Unsupported transition.")
    allowed_voices={"en-US-JennyNeural","en-US-AriaNeural","en-US-GuyNeural","en-GB-SoniaNeural","en-GB-RyanNeural","en-AU-NatashaNeural","sw-KE-RafikiNeural","sw-TZ-RehemaNeural"}
    if voice not in allowed_voices: raise HTTPException(400, "Unsupported narration voice.")
    if add_voiceover and (not __import__("importlib.util").util.find_spec("edge_tts") or os.getenv("UGC_VOICEOVER_ENABLED", "true").lower() not in {"1","true","yes","on"}):
        raise HTTPException(409, "AI voiceover requires Edge TTS and UGC_VOICEOVER_ENABLED=true. Install the base requirements and restart.")
    if not __import__("re").fullmatch(r"[+-]?(?:[0-9]|[1-9][0-9])%", voice_rate): raise HTTPException(400, "Voice rate must look like +0% or -10%.")
    if not __import__("re").fullmatch(r"[+-]?(?:[0-9]|[1-9][0-9])Hz", voice_pitch): raise HTTPException(400, "Voice pitch must look like +0Hz or -5Hz.")
    chosen_platforms = _platforms([x.strip() for x in platforms.split(",")])
    jid = uuid.uuid4().hex[:10]; daily_cap = _daily_video_cap()
    if not store.reserve_render(jid, daily_cap): raise HTTPException(429, f"Daily video limit of {daily_cap} reached (configured local day).")
    try: max_upload_mb = max(1, min(2048, int(os.getenv("MAX_UPLOAD_MB", "500"))))
    except ValueError: max_upload_mb = 500
    max_bytes = max_upload_mb * 1024 * 1024
    source_paths=[]; total=0; background_path=None
    try:
        for index, upload_file in enumerate(uploads, 1):
            suffix=Path(upload_file.filename or "upload.mp4").suffix.lower()
            if suffix not in {".mp4", ".mov", ".webm", ".m4v"}: raise HTTPException(415, f"Unsupported video type for {upload_file.filename}. Use MP4, MOV, WEBM or M4V.")
            dest=studio.OUT/f"{jid}_source_{index:02d}{suffix}"
            with dest.open("wb") as target:
                while chunk := await upload_file.read(1024 * 1024):
                    total += len(chunk)
                    if total > max_bytes: raise HTTPException(413, f"Combined upload limit is {max_upload_mb} MB.")
                    target.write(chunk)
            if not dest.is_file() or dest.stat().st_size == 0: raise HTTPException(400, f"Uploaded clip {upload_file.filename} is empty.")
            # Validate actual media stream rather than trusting the filename extension.
            media_meta=studio._probe_video(dest)
            try: max_duration=max(30,int(os.getenv("MAX_UPLOAD_DURATION_SECONDS","900")))
            except ValueError: max_duration=900
            if media_meta["duration"]>max_duration: raise HTTPException(413, f"Each source clip must be {max_duration//60} minutes or shorter.")
            source_paths.append(dest)
        background_path=None
        if background_file is not None:
            image_suffix=Path(background_file.filename or "background.jpg").suffix.lower()
            if image_suffix not in {".jpg", ".jpeg", ".png", ".webp"}: raise HTTPException(415, "Background must be JPG, PNG or WEBP.")
            background_path=studio.OUT/f"{jid}_background{image_suffix}"
            payload=await background_file.read(12*1024*1024+1)
            if not payload or len(payload)>12*1024*1024: raise HTTPException(413, "Background image must be smaller than 12 MB.")
            background_path.write_bytes(payload)
            try:
                from PIL import Image
                with Image.open(background_path) as image: image.verify()
            except Exception: raise HTTPException(415, "The selected background file is not a valid image.")
    except Exception:
        for path in source_paths: path.unlink(missing_ok=True)
        if background_path: background_path.unlink(missing_ok=True)
        for path in studio.OUT.glob(f"{jid}_source_*.*"): path.unlink(missing_ok=True)
        store.finish_render(jid, False)
        raise
    finally:
        for upload_file in uploads:
            try: await upload_file.close()
            except Exception: pass
        if background_file is not None:
            try: await background_file.close()
            except Exception: pass
    job = {"id": jid, "kind": "video", "idea": idea.strip(), "auto_post": False, "platforms": chosen_platforms,
           "status": "queued", "log": [f"Received {len(source_paths)} source clip(s). AI will analyse and assemble a single timeline."],
           "video": str(source_paths[0]), "source_videos": [str(p) for p in source_paths], "uploaded": True,
           "presenter": presenter, "color_preset": color_preset, "export_preset": export_preset,
           "transition": transition, "burn_subtitles": burn_subtitles, "add_voiceover": add_voiceover,
           "background_image": str(background_path) if background_path else "",
           "voice_settings": {"voice": voice, "rate": voice_rate, "pitch": voice_pitch},
           "created_at": store.now(), "source": "upload"}
    JOBS[jid]=job; store.save_job(job, "video")
    threading.Thread(target=studio.run_upload_job, args=(job,), daemon=True, name=f"ugc-upload-{jid}").start()
    return {"id": jid, "status": "queued", "bytes_received": total, "clips_received": len(source_paths)}


@app.get("/api/jobs", dependencies=[Depends(auth)])
def jobs(limit: int = Query(100, ge=1, le=500)):
    rows = store.list_jobs(limit, kind="video")
    for job in JOBS.values():
        if job.get("kind") == "video": store.save_job(job, "video")
    rows = store.list_jobs(limit, kind="video")
    return [_public(j) for j in rows]


@app.get("/api/jobs/{jid}", dependencies=[Depends(auth)])
def get_job(jid: str):
    job = _get_job(jid)
    return _public(job)


@app.get("/api/jobs/{jid}/video", dependencies=[Depends(auth)])
def video(jid: str, download: bool = False):
    job = _get_job(jid); p = _safe_media_path(job, "video")
    return FileResponse(p, media_type=mimetypes.guess_type(str(p))[0] or "video/mp4", filename=p.name if download else None)


@app.post("/api/jobs/{jid}/edit-plan", dependencies=[Depends(auth)])
def update_edit_plan(jid: str, body: EditPlanIn):
    job=_get_job(jid)
    if not job.get("uploaded"): raise HTTPException(409, "Timeline editing is currently available for uploaded-footage jobs.")
    if job.get("status") not in {"ready", "failed"}: raise HTTPException(409, "Wait until the current render has finished before editing the timeline.")
    source=Path(job.get("source_video") or "")
    if not source.is_file(): raise HTTPException(409, "The editable source is unavailable. Re-upload the original clips to revise this timeline.")
    duration=studio._probe_video(source)["duration"]
    clean=[]
    for item in body.segments:
        try: start=float(item.get("start")); end=float(item.get("end"))
        except (TypeError, ValueError): raise HTTPException(422, "Each timeline segment needs numeric start and end times.")
        if start < 0 or end <= start or end > duration or end-start < 1.2:
            raise HTTPException(422, f"Invalid segment range {start}–{end}; ranges must be within the {duration:.1f}s source and at least 1.2s long.")
        clean.append({"start":round(start,3),"end":round(end,3),"reason":str(item.get("reason") or "User-edited timeline")[:180]})
    job["edit_plan"]={**(job.get("edit_plan") or {}), "segments":clean, "hook":body.hook, "cta":body.cta,
                      "color_preset":body.color_preset,"export_preset":body.export_preset,"transition":body.transition}
    job["status"]="ready"; store.save_job(job,"video")
    return {"saved":True,"job":_public(job)}


@app.post("/api/jobs/{jid}/rerender", dependencies=[Depends(auth)])
def rerender_job(jid: str):
    job=_get_job(jid)
    if not job.get("uploaded"): raise HTTPException(409, "Timeline rerender is currently available for uploaded-footage jobs.")
    if job.get("status") not in {"ready", "failed"}: raise HTTPException(409, "This job is already processing.")
    if not job.get("edit_plan",{}).get("segments"): raise HTTPException(409, "Save a valid timeline before rendering.")
    if not Path(job.get("source_video") or "").is_file(): raise HTTPException(409, "The editable source is unavailable; re-upload the original clips.")
    job["status"]="queued"; store.save_job(job,"video")
    threading.Thread(target=studio.rerender_upload_job,args=(job,),daemon=True,name=f"ugc-rerender-{jid}").start()
    return {"id":jid,"status":"queued"}


@app.delete("/api/jobs/{jid}", dependencies=[Depends(auth)])
def delete_job(jid: str):
    job = _get_job(jid)
    if job.get("status") in {"queued", "checking", "planning", "rendering", "posting"}:
        raise HTTPException(409, "Cannot delete a job while it is running")
    linked=[p for p in store.posts_for_media_path(job.get("video","")) if p.get("status") in {"pending","approved","scheduled","processing","submitting","failed","partial","generating","unknown"}]
    if linked:
        raise HTTPException(409,"This video is still referenced by active or retryable publishing queue items. Delete/reject those queue items first.")
    for key in ("video", "source_video"):
        if job.get(key):
            try: Path(job[key]).unlink(missing_ok=True)
            except OSError: pass
    if job.get("background_image"):
        try: Path(job["background_image"]).unlink(missing_ok=True)
        except OSError: pass
    for raw_source in job.get("source_videos", []):
        try: Path(raw_source).unlink(missing_ok=True)
        except OSError: pass
    # Remove generated scene intermediates, concat lists and provider temp downloads too.
    for artifact in studio.OUT.glob(f"{jid}_*"):
        try:
            if artifact.is_file(): artifact.unlink(missing_ok=True)
        except OSError: pass
    if job.get("dir"):
        import shutil
        shutil.rmtree(job["dir"], ignore_errors=True)
    store.delete_job(jid); JOBS.pop(jid, None)
    return {"deleted": True, "id": jid}


@app.post("/api/jobs/{jid}/post", dependencies=[Depends(auth)])
def post(jid: str):
    """Compatibility route: create approval-required queue drafts; never publish directly."""
    job = _get_job(jid)
    _safe_media_path(job, "video")
    if job.get("status") not in {"ready", "posted"}: raise HTTPException(409, "Only a completed video can enter the publishing queue")
    creator_settings=store.get_json_setting("creator",DEFAULT_SETTINGS)
    queue_status="pending" if creator_settings.get("require_manual_approval",True) else "approved"
    created=[]
    captions=(job.get("plan") or {}).get("captions",{})
    existing = store.existing_job_platform_posts(job["id"])
    for platform in _platforms(job.get("platforms",[])):
        if platform in existing:
            created.append({"id":existing[platform]["id"],"platform":platform,"status":existing[platform]["status"],"existing":True})
            continue
        caption=captions.get(platform) or (job.get("plan") or {}).get("title") or job.get("idea","")
        if isinstance(caption,dict): caption=caption.get("description") or caption.get("title") or ""
        plan=job.get("plan") or {}
        script_text="\n".join([plan.get("hook", ""), *[x.get("veo_prompt", "") for x in plan.get("scenes", [])]])
        pid=store.add_post(platform,str(caption),job.get("idea",""),None,queue_status,job_id=job["id"],media_path=job["video"],script=script_text)
        created.append({"id":pid,"platform":platform,"status":queue_status})
    return {"queued":created,"message":"Drafts added to the queue. No post was published."}


@app.post("/api/photosets", dependencies=[Depends(auth)])
def create_photos(body: PhotoIn):
    if not os.getenv("GOOGLE_API_KEY"): raise HTTPException(409, "GOOGLE_API_KEY is required for photo generation")
    limit = _daily_photo_cap()
    if store.sets_today() >= limit: raise HTTPException(429, f"Daily photo-set limit of {limit} reached (configured local day).")
    jid = "p" + uuid.uuid4().hex[:9]
    if not store.reserve_photoset(jid, limit): raise HTTPException(429, f"Daily photo-set limit of {limit} reached (configured local day).")
    creator_settings=store.get_json_setting("creator",DEFAULT_SETTINGS)
    persona="\n".join([creator_settings.get("brand_voice",""),creator_settings.get("persona_prompt",""),"Niche: "+creator_settings.get("niche","general")])
    job = {"id": jid, "kind": "photos", "idea": body.idea.strip(), "shots": body.shots,
           "refine": body.refine, "persona":persona,"status": "queued", "log": [], "created_at": store.now()}
    JOBS[jid] = job; store.save_job(job, "photos")
    threading.Thread(target=photos.run_photo_job, args=(job,), daemon=True, name=f"ugc-photos-{jid}").start()
    return {"id": jid, "status": "queued"}


@app.get("/api/photosets", dependencies=[Depends(auth)])
def photo_history(limit: int = Query(50, ge=1, le=200)):
    return [_public(j) for j in store.list_jobs(limit, kind="photos")]


@app.delete("/api/photosets/{jid}", dependencies=[Depends(auth)])
def delete_photoset(jid: str):
    job=_get_job(jid)
    if job.get("kind")!="photos": raise HTTPException(404,"Photo set not found")
    if job.get("status") in {"queued","planning","rendering"}: raise HTTPException(409,"Cannot delete a photo set while it is generating")
    if job.get("dir"):
        import shutil
        shutil.rmtree(job["dir"],ignore_errors=True)
        Path(str(job["dir"])+".zip").unlink(missing_ok=True)
    store.delete_job(jid);JOBS.pop(jid,None)
    return {"deleted":True,"id":jid}


@app.get("/api/photosets/{jid}", dependencies=[Depends(auth)])
def get_photoset(jid: str):
    job = _get_job(jid)
    if job.get("kind") != "photos": raise HTTPException(404, "Photo set not found")
    return _public(job)


@app.get("/api/photosets/{jid}/image/{n}", dependencies=[Depends(auth)])
def photo(jid: str, n: int, download: bool = False):
    job = _get_job(jid)
    if job.get("kind") != "photos": raise HTTPException(404)
    d = Path(job.get("dir", "")).resolve(); f = d / f"{n:02d}.png"
    if not f.is_file() or f.parent != d: raise HTTPException(404, "Image not ready")
    return FileResponse(f, media_type="image/png", filename=f"{jid}_{n:02d}.png" if download else None)


@app.get("/api/photosets/{jid}/zip", dependencies=[Depends(auth)])
def photo_zip(jid: str):
    job = _get_job(jid)
    z = Path(str(job.get("dir", "")) + ".zip")
    if not z.is_file(): raise HTTPException(404, "Photo ZIP is not ready")
    return FileResponse(z, media_type="application/zip", filename=f"{jid}_photos.zip")


@app.get("/api/settings", dependencies=[Depends(auth)])
def read_settings():
    data = store.get_json_setting("creator", DEFAULT_SETTINGS)
    data["max_daily_posts"] = min(int(data.get("max_daily_posts", 3)), studio.PER_DAY)
    return data


@app.put("/api/settings", dependencies=[Depends(auth)])
def write_settings(body: SettingsIn):
    data = body.model_dump()
    data["max_daily_posts"] = min(int(data["max_daily_posts"]), studio.PER_DAY)
    if data["allow_auto_publish"]: raise HTTPException(400, "Automatic publishing is disabled. Review and approve posts manually.")
    store.save_json_setting("creator", data)
    # Keep an existing Autopilot target within the newly saved creator safety cap.
    autopilot_cfg=store.get_autopilot(DEFAULT_AUTOPILOT)
    new_cap = min(studio.PER_DAY, data["max_daily_posts"])
    if int(autopilot_cfg.get("daily_target",2)) > new_cap:
        autopilot_cfg["daily_target"] = new_cap
        autopilot_cfg["schedule_slots"] = (autopilot_cfg.get("schedule_slots") or ["09:00", "17:00"])[:new_cap]
        store.save_autopilot(autopilot_cfg)
    return {"saved": True, "settings": data}


@app.get("/api/connections", dependencies=[Depends(auth)])
def connections():
    from .tools.publisher import live_allowed, get_profile
    configured = bool(config.UPLOAD_POST_API_KEY and config.UPLOAD_POST_PROFILE)
    if not configured:
        return {"publisher":{"provider":"Upload-Post","configured":False,"live_enabled":False,
                "profile_configured":False,"message":"Set UPLOAD_POST_API_KEY and UPLOAD_POST_PROFILE in .env."},
                "oauth_supported_here":True,"platforms":studio.ALLOWED,
                "social_accounts":{p:{"connected":False,"status":"not_configured"} for p in studio.ALLOWED}}
    profile=get_profile()
    if profile.get("error"):
        return {"publisher":{"provider":"Upload-Post","configured":True,"live_enabled":False,
                "profile_configured":False,"message":profile["error"]},"oauth_supported_here":True,
                "platforms":studio.ALLOWED,"social_accounts":{p:{"connected":False,"status":"profile_unavailable"} for p in studio.ALLOWED}}
    accounts=profile.get("social_accounts") or {}
    social={}
    for platform in studio.ALLOWED:
        account=accounts.get(platform)
        connected=bool(account)
        reauth=bool(account.get("reauth_required")) if isinstance(account,dict) else False
        social[platform]={"connected":connected,"reauth_required":reauth,
            "status":"reauth_required" if reauth else ("connected" if connected else "not_connected"),
            "handle":(account.get("handle") or account.get("username") or account.get("display_name")) if isinstance(account,dict) else (account if isinstance(account,str) and account else ""),
            "display_name":account.get("display_name","") if isinstance(account,dict) else ""}
    any_connected=any(v.get("connected") and not v.get("reauth_required") for v in social.values())
    return {"publisher":{"provider":"Upload-Post","configured":True,"live_enabled":live_allowed() and any_connected,
            "profile_configured":True,"profile_username":profile.get("username",config.UPLOAD_POST_PROFILE),
            "message":"Connected account states are read from your Upload-Post profile."},
            "oauth_supported_here":True,"platforms":studio.ALLOWED,"social_accounts":social}


@app.post("/api/connections/connect", dependencies=[Depends(auth)])
def connect_accounts(body: ConnectIn, request: Request):
    from .tools.publisher import generate_connect_url
    platforms=_platforms(body.platforms)
    creator=store.get_json_setting("creator",DEFAULT_SETTINGS)
    public_url=(os.getenv("PUBLIC_APP_URL") or str(request.base_url)).rstrip("/")
    redirect_url=public_url+"/settings.html?connection=complete"
    try:
        url=generate_connect_url(platforms,redirect_url,creator.get("creator_name") or "UGC Creator")
        return {"access_url":url,"platforms":platforms,"expires_in":"48h"}
    except Exception as exc:
        raise HTTPException(502,f"Could not create social connection link: {str(exc)[:300]}")


@app.delete("/api/connections/{platform}", dependencies=[Depends(auth)])
def disconnect_account(platform: str):
    if platform not in studio.ALLOWED: raise HTTPException(400,"Unsupported platform")
    from .tools.publisher import disconnect_social
    try: return disconnect_social(platform)
    except Exception as exc: raise HTTPException(502,f"Could not disconnect {platform}: {str(exc)[:300]}")


@app.get("/api/autopilot", dependencies=[Depends(auth)])
def read_autopilot(): return store.get_autopilot(DEFAULT_AUTOPILOT)


@app.put("/api/autopilot", dependencies=[Depends(auth)])
def write_autopilot(body: AutopilotIn):
    data=body.model_dump()
    if data.get("provider") not in ("veo", "hailuo"): raise HTTPException(422,"Choose Veo or Hailuo as the video provider")
    data["platforms"]=_platforms(data.get("platforms") or [])
    if data["enabled"]:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try: ZoneInfo(os.getenv("AUTOPILOT_TIMEZONE", "Africa/Nairobi"))
        except (ZoneInfoNotFoundError, ValueError): raise HTTPException(409, "AUTOPILOT_TIMEZONE is invalid. Use an IANA timezone such as Africa/Nairobi.")
        # Autopilot creates private drafts only. Social accounts are required later
        # at publish time, not for ideation, rendering or draft creation.
        _require_ffmpeg()
    if data["auto_publish"]: raise HTTPException(400, "Autopilot only creates drafts. Automatic publishing is disabled.")
    if data["enabled"] and not os.getenv("GOOGLE_API_KEY"):
        raise HTTPException(409, "Configure GOOGLE_API_KEY for script writing and scoring before enabling Autopilot.")
    if data["enabled"] and data.get("provider", "veo") == "hailuo" and not os.getenv("FAL_KEY"):
        raise HTTPException(409, "Configure FAL_KEY before selecting Hailuo for Autopilot.")
    if data["enabled"] and not config.FIRECRAWL_API_KEY:
        raise HTTPException(409, "Configure FIRECRAWL_API_KEY before enabling trend-based Autopilot.")
    creator_settings=store.get_json_setting("creator",DEFAULT_SETTINGS)
    effective_cap = _daily_video_cap()
    if data["enabled"] and data["daily_target"] > effective_cap:
        raise HTTPException(422,f"Daily target cannot exceed the effective video limit of {effective_cap}/day. Increase VIDEOS_PER_DAY in .env or lower the target.")
    from datetime import datetime
    slots=[]
    for slot in data["schedule_slots"]:
        try: datetime.strptime(slot, "%H:%M")
        except (TypeError, ValueError): raise HTTPException(422, f"Invalid schedule time {slot}; use HH:MM")
        if slot not in slots: slots.append(slot)
    if not slots: raise HTTPException(422, "Add at least one schedule time")
    if data["enabled"] and len(slots) < data["daily_target"]:
        raise HTTPException(422, f"Add at least {data['daily_target']} schedule times for a daily target of {data['daily_target']} drafts. Each slot can trigger one run per day.")
    data["schedule_slots"]=sorted(slots)
    store.save_autopilot(data)
    from .autopilot import start_scheduler
    start_scheduler()
    return {"saved": True, "autopilot": data}


@app.get("/api/autopilot/status", dependencies=[Depends(auth)])
def autopilot_status():
    from . import autopilot
    return autopilot.status()


@app.get("/api/autopilot/runs", dependencies=[Depends(auth)])
def autopilot_runs(limit: int = Query(20, ge=1, le=100)): return store.list_autopilot_runs(limit)


@app.post("/api/autopilot/run-now", dependencies=[Depends(auth)])
def autopilot_run_now():
    cfg=store.get_autopilot(DEFAULT_AUTOPILOT)
    if not os.getenv("GOOGLE_API_KEY"): raise HTTPException(409, "Configure GOOGLE_API_KEY for script writing and scoring first")
    if cfg.get("provider", "veo") == "hailuo" and not os.getenv("FAL_KEY"): raise HTTPException(409, "Configure FAL_KEY for Hailuo first")
    if not config.FIRECRAWL_API_KEY: raise HTTPException(409, "Configure FIRECRAWL_API_KEY before running trend research")
    _require_ffmpeg()
    daily_cap=_daily_video_cap()
    if store.renders_today() >= daily_cap: raise HTTPException(429, f"Daily video generation limit ({daily_cap}) reached for the configured local day")
    from .autopilot import run_manual
    try: return run_manual(cfg)
    except Exception as exc:
        raise HTTPException(502,str(exc)[:300])


@app.get("/api/history", dependencies=[Depends(auth)])
def history(limit: int = Query(100, ge=1, le=500)):
    for job in list(JOBS.values()): store.save_job(job, job.get("kind", "video"))
    return [_public(j) for j in store.list_jobs(limit)]


@app.get("/api/analytics", dependencies=[Depends(auth)])
def analytics():
    jobs=store.list_jobs(1000, kind="video"); posts=store.list_posts(limit=1000)
    scored=[float(j["score"]) for j in jobs if j.get("score") is not None]
    return {"total_jobs":len(jobs), "ready":sum(j.get("status") in ("ready","posted") for j in jobs),
            "failed":sum(j.get("status")=="failed" for j in jobs), "rejected":sum(j.get("status")=="rejected" for j in jobs),
            "posted":sum(j.get("status")=="posted" for j in jobs), "average_score":round(sum(scored)/len(scored),1) if scored else None,
            "pending_posts":sum(p.get("status")=="pending" for p in posts), "approved_posts":sum(p.get("status")=="approved" for p in posts),
            "published_posts":sum(p.get("status")=="published" for p in posts),
            "partial_posts":sum(p.get("status")=="partial" for p in posts),
            "scheduled_posts":sum(p.get("status")=="scheduled" for p in posts),
            "processing_posts":sum(p.get("status") in {"processing", "submitting"} for p in posts),
            "generating_briefs":sum(p.get("status")=="generating" for p in posts),
            "unknown_posts":sum(p.get("status")=="unknown" for p in posts),
            "metrics_available":sum(bool(p.get("metrics")) and not (p.get("metrics") or {}).get("error") for p in posts),
            "metrics_note":"Only metrics returned by the configured publisher are included; no engagement values are estimated."}


@app.get("/api/queue", dependencies=[Depends(auth)])
def queue(status: str | None = None, limit: int = Query(100, ge=1, le=500)):
    return [_public_post(p) for p in store.list_posts(status=status, limit=limit)]


@app.post("/api/queue", dependencies=[Depends(auth)])
def queue_job(body: QueueIn):
    job=_get_job(body.job_id)
    if job.get("kind") != "video" or job.get("status") not in {"ready", "posted"} or not job.get("video"):
        raise HTTPException(409, "Only completed video jobs can enter the publishing queue")
    p=_safe_media_path(job,"video")
    captions=(job.get("plan") or {}).get("captions", {})
    created=[]
    existing = store.existing_job_platform_posts(job["id"])
    creator_settings=store.get_json_setting("creator",DEFAULT_SETTINGS)
    queue_status="pending" if creator_settings.get("require_manual_approval",True) else "approved"
    for platform in _platforms(body.platforms):
        if platform in existing:
            created.append({"id": existing[platform]["id"], "platform": platform, "status": existing[platform]["status"], "existing": True})
            continue
        cap=body.caption_override or captions.get(platform) or (job.get("plan") or {}).get("title") or job.get("idea", "")
        if isinstance(cap, dict): cap=cap.get("description") or cap.get("title") or ""
        plan=job.get("plan") or {}
        script_text="\n".join([plan.get("hook", ""), *[x.get("veo_prompt", "") for x in plan.get("scenes", [])]])
        post_id=store.add_post(platform, str(cap), job.get("idea", ""), body.scheduled_for, queue_status, job_id=job["id"], media_path=str(p), script=script_text)
        created.append({"id":post_id,"platform":platform,"status":queue_status})
    return {"created":created}


@app.post("/api/queue/publish-due", dependencies=[Depends(auth)])
def publish_due_queue():
    creator_settings=store.get_json_setting("creator",DEFAULT_SETTINGS)
    if config.DRY_RUN or creator_settings.get("fallback_test_mode",True):
        raise HTTPException(409,"Test mode is active. No due posts were published.")
    if os.getenv("ENABLE_LIVE_PUBLISHING","false").lower()!="true":
        raise HTTPException(409,"Live publishing is locked by ENABLE_LIVE_PUBLISHING.")
    if not config.UPLOAD_POST_API_KEY or not config.UPLOAD_POST_PROFILE:
        raise HTTPException(409,"Upload-Post credentials are missing.")
    from .tools.publisher import publish_due
    return {"results":publish_due()}


@app.put("/api/queue/{post_id}", dependencies=[Depends(auth)])
def update_queue(post_id: int, body: QueueUpdate):
    if body.status not in ALLOWED_QUEUE_STATES: raise HTTPException(400, "Status must be pending, approved or rejected")
    current = store.get_post(post_id)
    if not current: raise HTTPException(404, "Queue item not found")
    if current.get("status") not in {"pending", "approved", "rejected", "failed"}:
        raise HTTPException(409, f"Queue items in {current.get('status')} status cannot be edited. Synchronize or resolve the provider state first.")
    fields={}
    if body.scheduled_for is not None: fields["scheduled_for"]=body.scheduled_for
    if body.caption is not None: fields["caption"]=body.caption
    if body.status in {"approved","pending"}: fields["error"]=""
    store.set_status(post_id, body.status, **fields)
    return {"updated":True,"post":_public_post(store.get_post(post_id))}


@app.delete("/api/queue/{post_id}", dependencies=[Depends(auth)])
def delete_queue(post_id: int):
    post=store.get_post(post_id)
    if not post: raise HTTPException(404, "Queue item not found")
    if post.get("status") in {"scheduled","processing","submitting","generating","unknown"}:
        raise HTTPException(409,"This item is active at Upload-Post or the video engine. Synchronize its status or manage/cancel it in the provider dashboard before deleting the local record.")
    store.delete_post(post_id)
    return {"deleted":True,"id":post_id}


@app.post("/api/queue/{post_id}/resolve-unknown", dependencies=[Depends(auth)])
def resolve_unknown_queue_item(post_id: int, body: ResolveUnknownIn):
    post=store.get_post(post_id)
    if not post: raise HTTPException(404,"Queue item not found")
    if post.get("status")!="unknown": raise HTTPException(409,"Only items with unknown provider submission status can be resolved here")
    if body.resolution=="not_published":
        store.set_status(post_id,"failed",error="User checked Upload-Post and confirmed this item was not published. Safe to retry.")
    elif body.resolution=="published":
        store.set_status(post_id,"published",error="Marked published after user verification in Upload-Post.")
    else:
        raise HTTPException(422,"resolution must be 'not_published' or 'published'")
    return {"resolved":True,"post":_public_post(store.get_post(post_id))}


@app.post("/api/queue/{post_id}/publish", dependencies=[Depends(auth)])
def publish_queue_item(post_id: int):
    post=store.get_post(post_id)
    if not post: raise HTTPException(404, "Queue item not found")
    if post["status"] != "approved": raise HTTPException(409, "Approve this queue item before publishing")
    from .tools.publisher import live_allowed, publish_one_post
    if not live_allowed(): raise HTTPException(409, "Live publishing is locked. Check DRY_RUN, Settings fallback_test_mode, ENABLE_LIVE_PUBLISHING and Upload-Post credentials.")
    if not store.claim_post_for_submission(post_id): raise HTTPException(409, "This queue item is already being submitted or has changed status. Refresh the queue.")
    try:
        result=publish_one_post(post, schedule=False)
        store.set_status(post_id,"processing",job_id=result["provider_id"],provider_id_type=result["provider_id_type"])
        return {"accepted":True,"status":"processing","result":result}
    except Exception as exc:
        from .tools.publisher import is_connection_error, ProviderSubmissionUnknown
        if is_connection_error(str(exc)):
            store.set_status(post_id,"approved",error=str(exc)[:300])
            raise HTTPException(409,f"Social account connection issue: {str(exc)[:300]}")
        if isinstance(exc,ProviderSubmissionUnknown):
            store.set_status(post_id,"unknown",error=str(exc)[:300])
            raise HTTPException(502,f"Publisher submission status is unknown: {str(exc)[:300]}")
        store.set_status(post_id,"failed",error=str(exc)[:300])
        raise HTTPException(502,f"Publisher request failed: {str(exc)[:300]}")


@app.post("/api/queue/{post_id}/schedule", dependencies=[Depends(auth)])
def schedule_queue_item(post_id: int):
    post=store.get_post(post_id)
    if not post: raise HTTPException(404,"Queue item not found")
    if post["status"]!="approved": raise HTTPException(409,"Approve this queue item before scheduling")
    if not post.get("scheduled_for"): raise HTTPException(422,"Choose a preferred publish time first")
    from .tools.publisher import live_allowed, publish_one_post
    if not live_allowed(): raise HTTPException(409,"Live scheduling is locked. Check DRY_RUN, Settings fallback_test_mode, ENABLE_LIVE_PUBLISHING and Upload-Post credentials.")
    try:
        result=publish_one_post(post,schedule=True)
        store.set_status(post_id,"scheduled",job_id=result["provider_id"],provider_id_type=result["provider_id_type"])
        return {"scheduled":True,"status":"scheduled","result":result}
    except Exception as exc:
        from .tools.publisher import is_connection_error, ProviderSubmissionUnknown
        if is_connection_error(str(exc)):
            store.set_status(post_id,"approved",error=str(exc)[:300])
            raise HTTPException(409,f"Social account connection issue: {str(exc)[:300]}")
        if isinstance(exc,ValueError):
            store.set_status(post_id,"approved",error=str(exc)[:300])
            raise HTTPException(422,str(exc)[:300])
        if isinstance(exc,ProviderSubmissionUnknown):
            store.set_status(post_id,"unknown",error=str(exc)[:300])
            raise HTTPException(502,f"Provider scheduling status is unknown: {str(exc)[:300]}")
        store.set_status(post_id,"failed",error=str(exc)[:300])
        raise HTTPException(502,f"Scheduling failed: {str(exc)[:300]}")


@app.post("/api/queue/{post_id}/sync", dependencies=[Depends(auth)])
def sync_queue_item(post_id: int):
    post=store.get_post(post_id)
    if not post: raise HTTPException(404,"Queue item not found")
    if post["status"] not in {"scheduled","processing"} or not post.get("job_id"):
        raise HTTPException(409,"This queue item has no provider job to synchronize")
    from .tools.publisher import fetch_status, fetch_metrics
    id_type=post.get("provider_id_type") or ("job_id" if post["status"]=="scheduled" else "request_id")
    status=fetch_status(post["job_id"],id_type)
    if status.get("error"): raise HTTPException(502,status["error"])
    provider_status=status.get("status")
    if provider_status=="completed":
        results=status.get("results") or []
        skipped=[r for r in results if r.get("skipped") or r.get("status")=="skipped"]
        failed=[r for r in results if r.get("success") is False or r.get("status")=="failed"]
        if skipped or failed:
            store.set_status(post_id,"partial",error=f"Provider completed with {len(skipped)} skipped and {len(failed)} failed platform result(s).")
        else:
            store.set_status(post_id,"published")
        if id_type=="request_id" and not skipped and not failed:
            metrics=fetch_metrics(post["job_id"])
            if not metrics.get("error"): store.save_metrics(post_id,metrics)
    elif provider_status=="failed":
        store.set_status(post_id,"failed",error=status.get("message","Provider reports failure"))
    return {"provider_status":status,"queue_item":_public_post(store.get_post(post_id))}


@app.post("/api/queue/{post_id}/create-video", dependencies=[Depends(auth)])
def create_video_from_brief(post_id: int):
    _require_ffmpeg()
    post=store.get_post(post_id)
    if not post: raise HTTPException(404,"Queue item not found")
    if post.get("media_path") and Path(post["media_path"]).is_file(): raise HTTPException(409,"This queue item already has media")
    if post.get("status")=="generating": raise HTTPException(409,"A video is already being generated for this brief")
    if post.get("status")=="rejected": raise HTTPException(409,"Rejected briefs cannot be rendered")
    if not os.getenv("GOOGLE_API_KEY"): raise HTTPException(409,"Configure GOOGLE_API_KEY for script writing and scoring first")
    providers=["veo"] + (["hailuo"] if os.getenv("FAL_KEY") else [])
    autopilot_cfg=store.get_autopilot(DEFAULT_AUTOPILOT)
    provider=autopilot_cfg.get("provider","veo")
    if provider not in providers: provider=providers[0]
    creator_cfg=store.get_json_setting("creator",DEFAULT_SETTINGS)
    daily_cap=_daily_video_cap()
    jid=uuid.uuid4().hex[:10]
    if not store.reserve_render(jid,daily_cap): raise HTTPException(429,f"Daily video generation limit ({daily_cap}) reached for the configured local day")
    brief_idea="\n".join(["Create a UGC video using this approved brief.","Spoken script: "+str(post.get("script") or ""),"Visual direction: "+str(post.get("media_prompt") or ""),"Caption: "+str(post.get("caption") or "")])
    job={"id":jid,"kind":"video","idea":brief_idea,
         "auto_post":False,"provider":provider,"platforms":[post["platform"]],"status":"queued","log":[f"Created from content brief #{post_id}"],
         "quality_threshold":int(creator_cfg.get("score_threshold",82)),
         "persona":"\n".join([creator_cfg.get("brand_voice",""),creator_cfg.get("persona_prompt","")]),
         "source":"agent-brief","queue_post_id":post_id,"created_at":store.now()}
    JOBS[jid]=job;store.save_job(job,"video")
    store.set_status(post_id,"generating",job_id=jid,error="")
    threading.Thread(target=studio.run_job,args=(job,),daemon=True,name=f"ugc-brief-{jid}").start()
    return {"id":jid,"status":"queued"}


@app.get("/api/analytics/provider", dependencies=[Depends(auth)])
def provider_analytics():
    cached=store.get_json_setting("provider_analytics",{})
    return cached or {"data":None,"message":"No provider analytics have been fetched yet."}


@app.post("/api/analytics/refresh", dependencies=[Depends(auth)])
def refresh_analytics():
    from .tools.publisher import fetch_metrics, fetch_profile_analytics, get_profile
    connected_profile=get_profile()
    if connected_profile.get("error"):
        return {"profile_error":connected_profile["error"],"refreshed_posts":[]}
    accounts=connected_profile.get("social_accounts") or {}
    connected=[p for p,a in accounts.items() if a and not (isinstance(a,dict) and a.get("reauth_required"))]
    profile=fetch_profile_analytics(connected,days=30)
    if profile.get("error"):
        return {"profile_error":profile["error"],"refreshed_posts":[]}
    store.save_json_setting("provider_analytics",{"fetched_at":store.now(),"data":profile})
    refreshed=[]; errors=[]
    for post in store.published_posts(100):
        if not post.get("job_id") or post.get("provider_id_type") not in ("", "request_id"): continue
        result=fetch_metrics(post["job_id"])
        if not result.get("error"):
            store.save_metrics(post["id"],result); refreshed.append(post["id"])
        else: errors.append({"id":post["id"],"error":result["error"]})
    return {"profile_refreshed":True,"refreshed_posts":refreshed,"post_errors":errors}


@app.get("/api/trends", dependencies=[Depends(auth)])
def trends(query: str = Query(..., min_length=2, max_length=300)):
    from .tools.trends import search_trends
    result=search_trends(query)
    if result.get("error"): raise HTTPException(502,result["error"])
    return result


@app.post("/api/agent/run", dependencies=[Depends(auth)])
async def run_agent_pipeline(body: dict):
    pipeline=str(body.get("pipeline","create"))
    niche=str(body.get("niche") or store.get_json_setting("creator",DEFAULT_SETTINGS).get("niche") or "general")
    if pipeline not in {"create","learn"}: raise HTTPException(400,"pipeline must be create or learn")
    if pipeline == "create" and not config.FIRECRAWL_API_KEY: raise HTTPException(409,"Configure FIRECRAWL_API_KEY before running trend research")
    if not os.getenv("GOOGLE_API_KEY"): raise HTTPException(409,"Configure GOOGLE_API_KEY before running AI agent workflows")
    try:
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService
        from google.genai import types
        from . import agents
        app_name="ugc_engine_ui"; user_id="local_dashboard"
        session_service=InMemorySessionService()
        agent=agents.create_pipeline if pipeline=="create" else agents.learn_pipeline
        runner=Runner(agent=agent,app_name=app_name,session_service=session_service)
        creator_settings=store.get_json_setting("creator",DEFAULT_SETTINGS)
        requested = body.get("platforms") or config.PLATFORMS
        if isinstance(requested, str): requested = [x.strip() for x in requested.split(",") if x.strip()]
        chosen_platforms = _platforms(requested)
        state={"niche":niche,"platforms":", ".join(chosen_platforms),
               "brand_voice":body.get("brand_voice",creator_settings.get("brand_voice","Friendly and direct"))+"\nCreator persona: "+creator_settings.get("persona_prompt",""),
               "posts_per_cycle":int(body.get("posts_per_cycle",3)),
               "learnings":store.get_learnings(10), "qa_feedback":"none", "trends":"", "briefs":"", "drafts":"", "analysis":""}
        session=await session_service.create_session(app_name=app_name,user_id=user_id,state=state)
        existing_post_ids={p["id"] for p in store.list_posts(limit=500)}
        instruction=(f"Run the {pipeline} workflow for niche {niche}. Use the configured platforms and brand voice. "
                     "Only create pending content drafts; do not publish anything. Follow all QA safeguards.")
        message=types.Content(role="user",parts=[types.Part(text=instruction)])
        final_text=""
        async for event in runner.run_async(user_id=user_id,session_id=session.id,new_message=message):
            if getattr(event,"is_final_response",lambda:False)():
                parts=getattr(getattr(event,"content",None),"parts",[]) or []
                final_text="\n".join(getattr(part,"text","") for part in parts if getattr(part,"text",None))
        new_posts=[p for p in store.list_posts(limit=500) if p["id"] not in existing_post_ids]
        return {"pipeline":pipeline,"niche":niche,"result":final_text or "Workflow completed. Review the content queue for drafts.","queued":len(new_posts)}
    except ImportError as exc:
        raise HTTPException(503,f"Google ADK is not installed correctly: {exc}")
    except Exception as exc:
        raise HTTPException(502,f"Agent workflow failed: {str(exc)[:400]}")


@app.get("/api/learnings", dependencies=[Depends(auth)])
def learnings(limit: int = Query(50, ge=1, le=200)): return store.list_learnings(limit)


@app.post("/api/learnings", dependencies=[Depends(auth)])
def add_learning(body: dict):
    insight=str(body.get("insight","")).strip()
    if not insight or len(insight)>1000: raise HTTPException(400,"Provide an insight up to 1000 characters")
    store.add_learning(insight); return {"saved":True}


@app.on_event("startup")
def startup():
    # Resume jobs that were durably queued but had not started. Provider operations
    # already in progress cannot be resumed safely without a provider operation ID.
    resumable_run_ids = set()
    for job in store.list_jobs(500):
        status = job.get("status")
        kind = job.get("kind", "video")
        if status == "queued":
            can_resume = True
            if kind == "video" and not job.get("uploaded"):
                can_resume = store.reserve_render(job["id"], _daily_video_cap())
            elif kind == "photos":
                can_resume = store.reserve_photoset(job["id"], _daily_photo_cap())
            if can_resume:
                JOBS[job["id"]] = job
                if job.get("autopilot_run_id"):
                    resumable_run_ids.add(int(job["autopilot_run_id"]))
                if kind == "photos":
                    target = photos.run_photo_job
                elif job.get("uploaded"):
                    target = studio.run_upload_job
                else:
                    target = studio.run_job
                try:
                    threading.Thread(target=target, args=(job,), daemon=True, name=f"ugc-resume-{job['id']}").start()
                    if job.get("autopilot_run_id"):
                        from .autopilot import _watch_job
                        threading.Thread(target=_watch_job, args=(int(job["autopilot_run_id"]), job), daemon=True).start()
                except Exception as exc:
                    job["status"] = "interrupted"
                    job["error"] = f"Could not restart queued worker: {str(exc)[:200]}"
                    if kind == "video" and not job.get("uploaded"): store.finish_render(job["id"], False)
                    elif kind == "photos": store.finish_photoset(job["id"], False)
                    store.save_job(job, kind)
                    if job.get("autopilot_run_id"): resumable_run_ids.discard(int(job["autopilot_run_id"]))
                else:
                    continue
            else:
                job["status"] = "interrupted"
                job["error"] = "Queued job could not be resumed because its daily quota is exhausted. Retry it on the next local day."
                if job.get("queue_post_id"):
                    try: store.set_status(int(job["queue_post_id"]), "failed", error=job["error"])
                    except Exception: pass
        elif status in {"ready", "posted"} and kind == "video":
            store.finish_render(job["id"], True)
        elif status == "done" and kind == "photos":
            store.finish_photoset(job["id"], True)
        elif status in {"failed", "rejected", "interrupted"} and kind == "video":
            store.finish_render(job["id"], False)
        elif status in {"failed", "interrupted"} and kind == "photos":
            store.finish_photoset(job["id"], False)
        elif status in {"checking", "planning", "rendering", "posting"}:
            job["status"] = "interrupted"
            job.setdefault("log", []).append("Server restarted while this job was already running. The provider operation was not duplicated; retry the job manually.")
            if kind == "video": store.finish_render(job["id"], False)
            elif kind == "photos": store.finish_photoset(job["id"], False)
            if job.get("queue_post_id"):
                try: store.set_status(int(job["queue_post_id"]), "failed", error="Video generation was interrupted by a server restart. You can retry the brief.")
                except Exception: pass
        if status in {"queued", "checking", "planning", "rendering", "posting"}:
            store.save_job(job, kind)
        JOBS[job["id"]] = job
    store.interrupt_active_autopilot_runs(resumable_run_ids)
    from .autopilot import start_scheduler
    start_scheduler()


STATIC_DIR=Path(__file__).parent.parent/"static"
app.mount("/",StaticFiles(directory=STATIC_DIR,html=True),name="ui")
