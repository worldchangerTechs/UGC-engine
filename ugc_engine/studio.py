"""Idea -> viral-checked prompt -> video (Veo or Hailuo) -> download / multi-platform auto-post."""
import json, os, subprocess, time, shutil
from pathlib import Path
import requests
from google import genai
from google.genai import types
from . import config, store

def _bounded_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try: value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError): value = default
    return max(minimum, min(maximum, value))


TEXT_MODEL = os.getenv("TEXT_MODEL", "gemini-2.5-flash")
VIDEO_MODEL = os.getenv("VIDEO_MODEL", "veo-3.1-generate-preview")
HAILUO_MODEL = os.getenv("HAILUO_MODEL", "fal-ai/minimax/hailuo-2.3/pro/text-to-video")
TARGET = _bounded_int("VIRAL_TARGET", 90, 1, 100)
MAX_REV = _bounded_int("MAX_REVISIONS", 4, 0, 8)
MAX_SCENES = _bounded_int("MAX_SCENES", 3, 1, 8)
RES = os.getenv("VIDEO_RESOLUTION", "1080p")
PER_DAY = _bounded_int("VIDEOS_PER_DAY", 2, 1, 100)
ALLOWED = ["tiktok", "youtube", "facebook", "instagram", "threads"]
OUT = Path(os.getenv("OUTPUT_DIR", "videos")); OUT.mkdir(parents=True, exist_ok=True)
BASE = "https://api.upload-post.com/api"
_client = None

def _c():
    global _client
    if _client is None:
        if not os.getenv("GOOGLE_API_KEY"):
            raise RuntimeError("GOOGLE_API_KEY is not configured")
        _client = genai.Client(api_key=os.getenv("GOOGLE_API_KEY"))
    return _client

def _json(prompt: str) -> dict:
    """Request JSON from Gemini with bounded retries for transient provider failures."""
    last = None
    for attempt in range(3):
        try:
            r = _c().models.generate_content(model=TEXT_MODEL, contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json"))
            raw = (r.text or "").strip()
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
            data = json.loads(raw)
            if not isinstance(data, dict): raise ValueError("The AI provider returned JSON that was not an object")
            return data
        except Exception as exc:
            last = exc
            message = str(exc).lower()
            retryable = any(x in message for x in ("429", "resource_exhausted", "500", "502", "503", "504", "temporarily unavailable", "timeout"))
            if not retryable or attempt == 2: break
            time.sleep(2 ** (attempt + 1))
    raise RuntimeError(f"Gemini request failed: {str(last)[:300]}") from last


def _validate_plan(plan: dict) -> dict:
    if not isinstance(plan.get("title"), str) or not plan["title"].strip():
        raise RuntimeError("The AI returned a video plan without a title")
    scenes = plan.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise RuntimeError("The AI returned a video plan without any scenes")
    clean = []
    for scene in scenes[:MAX_SCENES]:
        prompt = scene.get("veo_prompt") if isinstance(scene, dict) else None
        if not isinstance(prompt, str) or not prompt.strip():
            raise RuntimeError("The AI returned a scene without a usable video prompt")
        clean.append({**scene, "veo_prompt": prompt.strip()})
    plan["scenes"] = clean
    if not isinstance(plan.get("voiceover"), str): plan["voiceover"] = ""
    if not isinstance(plan.get("captions"), dict): plan["captions"] = {}
    return plan

CAPS = '"captions":{"tiktok":str,"instagram":str,"facebook":str,"youtube":{"title":str (max 70 chars),"description":str}}'
PLAN = """You are an expert short-form video director. Turn the idea into a vertical 9:16 video plan.
Return ONLY JSON: {"title":str,"hook":str,"voiceover":str,"cta":str,"scenes":[{"seconds":8,"veo_prompt":str}],""" + CAPS + """}
Rules: voiceover is a natural, conversational UGC creator narration (about 35-70 words for a 15-30 second video), not a corporate ad. Do not invent product features, testimonials, prices, guarantees or health claims. Extract product name, audience, real benefits, proof supplied by the user, objections and CTA from the brief; if a fact is missing, do not invent it. CTA must be soft and truthful. Each scene is one continuous clip of at most 8 seconds. Every veo_prompt names subject, action, camera move, lighting, visual style, ambient sound and any spoken line in quotes. Keep one shared visual identity, wardrobe, presenter appearance, product packaging, location palette and lighting direction across all scenes. Scene 1 lands the hook in the first 2 seconds. Scenes flow into each other. No real people, brands, logos or copyrighted characters unless the user supplied rights-cleared references. Captions are short, native to each platform, and end with 3-5 hashtags where the platform uses them."""
SCORE = """You are a strict short-form analyst. Score this plan 0-100 for viral potential (hook strength,
retention, shareability, trend fit, clarity). You have no live data; judge on craft. Most ideas deserve 40-75.
Return ONLY JSON: {"score":number,"verdict":str,"fixes":[str]} with up to 4 concrete fixes."""
REVISE = "Apply every fix to the plan, keep the core idea and the same JSON shape. Return ONLY the full plan."

PRESENTER_PROFILES = {
    "friendly_creator": "One friendly, relatable adult UGC creator; warm smile, natural gestures, approachable everyday wardrobe, conversational delivery. Keep the same face, hair, wardrobe and age across every scene.",
    "expert_demonstrator": "One confident adult product demonstrator; calm, precise gestures, clean neutral wardrobe, knowledgeable but not clinical delivery. Keep the same face, hair, wardrobe and age across every scene.",
    "lifestyle_creator": "One relaxed adult lifestyle creator; candid natural movement, contemporary casual wardrobe, authentic home/lifestyle setting. Keep the same face, hair, wardrobe and age across every scene.",
    "hands_only": "No visible face; use consistent hands-only product demonstration, matching skin tone, sleeves, tabletop and lighting across every scene."
}


def make_plan(idea, log, persona=None, presenter_key=None):
    context = ("\nCreator guidance (follow this consistently):\n" + str(persona)) if persona else ""
    try:
        learnings = store.get_learnings(8)
        context += "\nReusable creator learnings (apply when relevant):\n" + learnings
    except Exception:
        pass
    presenter_key = presenter_key or os.getenv("UGC_DEFAULT_PRESENTER", "friendly_creator")
    presenter = PRESENTER_PROFILES.get(presenter_key, PRESENTER_PROFILES["friendly_creator"])
    context += "\nPresenter profile (keep consistent across every scene):\n" + presenter
    plan = _validate_plan(_json(PLAN + f"\nMax scenes: {MAX_SCENES}\n{context}\nProduct/campaign brief:\n{idea}"))
    best, history = None, []
    for r in range(MAX_REV + 1):
        sc = _json(SCORE + "\n\nPlan:\n" + json.dumps(plan))
        if not isinstance(sc.get("score"), (int, float)):
            raise RuntimeError("The AI scoring response did not include a numeric score")
        s = float(sc.get("score", 0)); history.append(round(s))
        log(f"Viral check round {r + 1}: {round(s)}")
        if best is None or s > best[0]: best = (s, plan, sc)
        if s >= TARGET or r == MAX_REV: break
        log(f"Revising with {len(sc.get('fixes', []))} fixes")
        plan = _validate_plan(_json(REVISE + "\n\nPlan:\n" + json.dumps(plan) + "\n\nFixes:\n" + json.dumps(sc.get("fixes", []))))
    s, plan, sc = best
    return {"plan": plan, "history": history, "score": round(s), "verdict": sc.get("verdict", ""), "passed": s >= TARGET}

def captions_for(description: str) -> dict:
    result = _json("Write platform captions for this finished video using only the supplied context. Do not invent product claims or facts. Return ONLY JSON: {" + CAPS + "}\n\nVideo context:\n" + description)
    captions = result.get("captions")
    if not isinstance(captions, dict): raise RuntimeError("The AI did not return platform captions")
    return {"captions": captions}

def pick_idea(niche: str | None = None) -> str:
    from .tools.trends import search_trends
    selected_niche = niche or config.NICHE
    t = search_trends(f"trending short video ideas {selected_niche} this week")
    if t.get("error"):
        raise RuntimeError(t["error"])
    if not t.get("results"):
        raise RuntimeError("Trend research returned no usable results")
    return _json(f'Pick ONE fresh short-video idea for the niche "{selected_niche}" from these trends. '
                 'Return ONLY JSON {"idea":str}\n' + json.dumps(t))["idea"]

# ---- video providers -------------------------------------------------------
def render_veo(prompt, path):
    try:
        conf = types.GenerateVideosConfig(aspect_ratio="9:16", resolution=RES)
    except Exception:
        conf = types.GenerateVideosConfig(aspect_ratio="9:16")
    op = _c().models.generate_videos(model=VIDEO_MODEL, prompt=prompt, config=conf)
    try: timeout_seconds = max(60, min(7200, int(os.getenv("VIDEO_GENERATION_TIMEOUT_SECONDS", "2400"))))
    except ValueError: timeout_seconds = 2400
    deadline = time.monotonic() + timeout_seconds
    while not op.done:
        if time.monotonic() >= deadline:
            raise TimeoutError("Veo generation exceeded VIDEO_GENERATION_TIMEOUT_SECONDS. Check provider status before retrying.")
        time.sleep(10)
        op = _c().operations.get(op)
    vids = getattr(op.response, "generated_videos", None)
    if not vids: raise RuntimeError("Veo returned no video (possibly blocked by a safety filter).")
    _c().files.download(file=vids[0].video); vids[0].video.save(str(path))

def render_hailuo(prompt, path):
    import fal_client   # reads FAL_KEY
    res = fal_client.subscribe(HAILUO_MODEL, arguments={"prompt": prompt})
    url = (res.get("video") or {}).get("url")
    if not url: raise RuntimeError("Hailuo returned no video.")
    raw = path.with_suffix(".raw.mp4")
    try:
        with requests.get(url, timeout=(20, 300), stream=True) as response:
            response.raise_for_status()
            with raw.open("wb") as target:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk: target.write(chunk)
        subprocess.run(["ffmpeg", "-y", "-i", str(raw), "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-movflags", "+faststart", str(path)], check=True, capture_output=True, timeout=1800)
    finally:
        raw.unlink(missing_ok=True)

def _add_voiceover(video_path: Path, narration: str, job_id: str, log, voice_settings: dict | None = None):
    """Optionally synthesize a natural narration using Edge TTS and mix it into the generated video."""
    if os.getenv("UGC_VOICEOVER_ENABLED", "true").lower() not in {"1", "true", "yes", "on"} or not narration.strip():
        return
    try:
        import asyncio
        import edge_tts
        voice_settings = voice_settings or {}
        voice = voice_settings.get("voice") or os.getenv("UGC_VOICE", "en-US-JennyNeural")
        rate = voice_settings.get("rate") or os.getenv("UGC_VOICE_RATE", "+0%")
        pitch = voice_settings.get("pitch") or os.getenv("UGC_VOICE_PITCH", "+0Hz")
        volume = voice_settings.get("volume") or os.getenv("UGC_VOICE_VOLUME", "+0%")
        audio_path = OUT / f"{job_id}_voiceover.mp3"
        subtitle_path = OUT / f"{job_id}_voiceover.vtt"
        mixed_path = OUT / f"{job_id}_vo.mp4"
        async def synthesize():
            await edge_tts.Communicate(narration.strip(), voice, rate=rate, pitch=pitch, volume=volume).save(str(audio_path), str(subtitle_path))
        asyncio.run(synthesize())
        meta = _probe_video(video_path)
        if meta["has_audio"]:
            filt = "[0:a]volume=0.22[bed];[1:a]volume=1.0[voice];[bed][voice]amix=inputs=2:duration=first:dropout_transition=2[a]"
            maps = ["-map", "0:v:0", "-map", "[a]"]
        else:
            filt = "[1:a]volume=1.0[a]"
            maps = ["-map", "0:v:0", "-map", "[a]"]
        subprocess.run(["ffmpeg", "-y", "-i", str(video_path), "-i", str(audio_path), "-filter_complex", filt,
                        *maps, "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(mixed_path)],
                       check=True, capture_output=True, timeout=300)
        mixed_path.replace(video_path)
        audio_path.unlink(missing_ok=True)
        burn_subtitles = voice_settings.get("burn_subtitles") if voice_settings and "burn_subtitles" in voice_settings else os.getenv("UGC_BURN_SUBTITLES", "true").lower() in {"1", "true", "yes", "on"}
        if burn_subtitles and subtitle_path.is_file():
            try:
                _burn_subtitles(video_path, subtitle_path, job_id, log, vtt=True)
            except Exception as sub_error:
                log(f"Voiceover was added, but animated subtitle rendering was skipped: {str(sub_error)[:140]}")
        subtitle_path.unlink(missing_ok=True)
        log(f"Added AI voiceover using {voice} with configured rate, pitch and volume.")
    except Exception as exc:
        log(f"AI voiceover was not added; the generated video remains available with its original audio. Reason: {str(exc)[:180]}")


def render(plan, job_id, provider, log, voice_settings: dict | None = None) -> Path:
    fn = render_hailuo if provider == "hailuo" else render_veo
    scenes, parts = plan["scenes"][:MAX_SCENES], []
    for i, sc in enumerate(scenes, 1):
        log(f"Rendering scene {i} of {len(scenes)} with {provider}")
        p = OUT / f"{job_id}_{i}.mp4"; fn(sc["veo_prompt"], p); parts.append(p)
    final = OUT / f"{job_id}.mp4"
    lst = None
    if len(parts) == 1:
        parts[0].rename(final)
    else:
        lst = OUT / f"{job_id}_list.txt"
        lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
        subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "libx264", "-preset", "slow",
                        "-crf", "18", "-c:a", "aac", "-movflags", "+faststart", str(final)], check=True, capture_output=True)
    settings = store.get_json_setting("creator", {"auto_delete_raw": False})
    if settings.get("auto_delete_raw"):
        for part in parts: part.unlink(missing_ok=True)
        if lst: lst.unlink(missing_ok=True)
    if plan.get("voiceover"):
        _add_voiceover(final, str(plan.get("voiceover") or ""), job_id, log, voice_settings)
    return final

# ---- posting ---------------------------------------------------------------
def post(path: Path, plan: dict, platforms: list[str]) -> dict:
    """Legacy compatibility guard: direct auto-post is intentionally disabled.

    All publishing must go through the approved SQLite queue and the single
    Upload-Post adapter in tools.publisher, which applies connection checks,
    idempotency and the server-side safety gates.
    """
    raise RuntimeError("Direct auto-post is disabled. Add the rendered video to the approved publishing queue instead.")


# ---- jobs --------------------------------------------------------------------

def _notify_owner(job: dict):
    """Send optional SMTP completion email when the user has configured SMTP."""
    settings = store.get_json_setting("creator", {})
    recipient = (settings.get("notification_email") or "").strip()
    host = os.getenv("SMTP_HOST", "").strip()
    if not recipient or not host:
        return
    import smtplib
    from email.message import EmailMessage
    msg = EmailMessage()
    msg["Subject"] = f"UGC Engine job {job.get('status')}: {job.get('id')}"
    msg["From"] = os.getenv("SMTP_FROM", os.getenv("SMTP_USER", "ugc-engine@localhost"))
    msg["To"] = recipient
    msg.set_content(f"Your UGC Engine job {job.get('id')} finished with status: {job.get('status')}.\n\nIdea: {job.get('idea','')}\nScore: {job.get('score','not available')}\nError: {job.get('error','none')}")
    with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=20) as server:
        if os.getenv("SMTP_TLS", "true").lower() == "true": server.starttls()
        user=os.getenv("SMTP_USER", ""); password=os.getenv("SMTP_PASSWORD", "")
        if user: server.login(user,password)
        server.send_message(msg)

def run_job(job: dict):
    def persist():
        store.save_job(job, "video")
    def log(message):
        job.setdefault("log", []).append(str(message))
        persist()
    try:
        job["status"] = "checking"; persist()
        res = make_plan(job["idea"], log, job.get("persona"), job.get("presenter")); job.update(res); persist()
        minimum = job.get("quality_threshold")
        if minimum is not None and res["score"] < int(minimum):
            job["status"] = "rejected"
            store.finish_render(job["id"], False)
            log(f"Quality safeguard stopped rendering: score {res['score']} is below threshold {int(minimum)}.")
            persist()
            if job.get("queue_post_id"):
                store.set_status(int(job["queue_post_id"]), "rejected", error=f"Quality score {res['score']} is below threshold {int(minimum)}")
        else:
            job["status"] = "rendering"; persist()
            job["video"] = str(render(res["plan"], job["id"], job.get("provider", "veo"), log, job.get("voice_settings")))
            job["status"] = "ready"; persist()
            store.finish_render(job["id"], True)
            if job.get("queue_post_id"):
                creator_cfg = store.get_json_setting("creator", {"require_manual_approval": True})
                queue_status = "pending" if creator_cfg.get("require_manual_approval", True) else "approved"
                store.set_status(int(job["queue_post_id"]), queue_status, media_path=job["video"], job_id=job["id"], error="") 
            if job.get("auto_post"):
                log("Automatic publishing is disabled. Add this video to the publishing queue for manual approval.")
    except Exception as e:
        job["status"], job["error"] = "failed", str(e)[:400]
        store.finish_render(job["id"], False)
        persist()
        if job.get("queue_post_id"):
            store.set_status(int(job["queue_post_id"]), "failed", error=str(e)[:300])
    try: _notify_owner(job)
    except Exception as mail_error: log(f"Email notification failed: {str(mail_error)[:160]}")

def _probe_video(path: Path) -> dict:
    """Read reliable media metadata with ffprobe."""
    if not shutil.which("ffprobe"):
        raise RuntimeError("ffprobe is required for AI footage editing (install FFmpeg with ffprobe).")
    result = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                            check=True, capture_output=True, text=True, timeout=60)
    data = json.loads(result.stdout or "{}")
    streams = data.get("streams", [])
    video = next((x for x in streams if x.get("codec_type") == "video"), None)
    if not video:
        raise RuntimeError("The uploaded file does not contain a video stream.")
    duration = float((data.get("format") or {}).get("duration") or video.get("duration") or 0)
    if duration <= 0:
        raise RuntimeError("Could not determine the uploaded video's duration.")
    return {"duration": duration, "width": int(video.get("width") or 0), "height": int(video.get("height") or 0),
            "has_audio": any(x.get("codec_type") == "audio" for x in streams)}


def _analyse_footage(path: Path, meta: dict, brief: str, log) -> dict:
    """Sample frames and ask Gemini vision for a conservative edit decision list."""
    import tempfile
    duration = meta["duration"]
    sample_count = max(4, min(18, int(duration // 3) + 1))
    timestamps = sorted(set(round(min(max(0.2, duration - 0.2), duration * i / sample_count), 2)
                           for i in range(sample_count)))
    with tempfile.TemporaryDirectory(prefix="ugc_frames_") as tmp:
        frames = []
        for index, stamp in enumerate(timestamps):
            frame = Path(tmp) / f"frame_{index:02d}.jpg"
            subprocess.run(["ffmpeg", "-y", "-ss", str(stamp), "-i", str(path), "-frames:v", "1",
                            "-vf", "scale=480:-2", "-q:v", "5", str(frame)],
                           check=True, capture_output=True, timeout=90)
            if frame.is_file() and frame.stat().st_size:
                frames.append((stamp, frame.read_bytes()))
        if len(frames) < 3:
            raise RuntimeError("Not enough usable frames could be extracted to analyse this footage.")
        log(f"AI director is reviewing {len(frames)} sampled frames across {duration:.1f} seconds of footage.")
        prompt = f"""You are a professional UGC short-form video editor. Analyse the attached video frames in chronological order. Each frame is labelled with its timestamp in seconds. Create an edit decision list using ONLY time ranges that exist in the source video.\n\nCreator brief: {brief or 'Create an engaging, natural UGC-style social video. Do not invent product claims.'}\n\nVideo duration: {duration:.2f} seconds.\n\nReturn ONLY JSON with this shape: {{"title":"short edit title","creative_direction":"one sentence","segments":[{{"start":0.0,"end":4.0,"reason":"why this moment works"}}],"hook":"short on-screen hook, max 8 words","cta":"short optional CTA, max 6 words","captions_context":"factual summary of visible content, no invented claims"}}.\n\nRules: choose 3 to 8 strong, non-overlapping segments; each segment must be at least 1.2 seconds; keep total runtime between 8 and 45 seconds when source duration permits; prefer clear, stable, expressive/action-rich moments; create a strong opening; arrange segments in a compelling order but do not falsify events; all start/end values must be within 0 and {duration:.2f}; do not include any segment whose end is <= start; never invent what is not visible; no copyrighted music suggestions."""
        contents = [prompt]
        for stamp, payload in frames:
            contents.append(f"Frame timestamp: {stamp:.2f} seconds")
            contents.append(types.Part.from_bytes(data=payload, mime_type="image/jpeg"))
        result = None
        last_error = None
        for attempt in range(3):
            try:
                result = _c().models.generate_content(model=TEXT_MODEL, contents=contents,
                    config=types.GenerateContentConfig(response_mime_type="application/json"))
                break
            except Exception as exc:
                last_error = exc
                message = str(exc).lower()
                retryable = any(token in message for token in ("429", "resource_exhausted", "500", "502", "503", "504", "temporarily unavailable", "timeout"))
                if not retryable or attempt == 2:
                    raise RuntimeError(f"Gemini footage analysis failed: {str(exc)[:240]}") from exc
                time.sleep(2 ** (attempt + 1))
        if result is None:
            raise RuntimeError(f"Gemini footage analysis failed: {str(last_error)[:240]}")
        raw = (result.text or "").strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        plan = json.loads(raw)
        if not isinstance(plan, dict) or not isinstance(plan.get("segments"), list):
            raise RuntimeError("AI editor returned an invalid edit decision list.")
        clean = []
        for seg in plan["segments"][:8]:
            if not isinstance(seg, dict):
                continue
            try: a, b = float(seg["start"]), float(seg["end"])
            except (KeyError, TypeError, ValueError):
                continue
            a, b = max(0.0, a), min(duration, b)
            if b - a >= 1.2:
                clean.append({"start": round(a, 3), "end": round(b, 3), "reason": str(seg.get("reason", "Selected by AI editor"))[:180]})
        # Preserve the AI director's requested creative sequence. Reject overlapping source ranges,
        # but do not sort by timestamp: a deliberate hook-first montage may reorder moments.
        nonoverlap=[]; used=[]
        for seg in clean:
            overlaps = any(not (seg["end"] <= prior["start"] or seg["start"] >= prior["end"]) for prior in used)
            if not overlaps:
                nonoverlap.append(seg); used.append(seg)
        if len(nonoverlap) < 2:
            nonoverlap = [{"start": 0.0, "end": round(min(duration, 30.0), 3), "reason": "Full source fallback: AI did not identify enough safe cuts"}]
        plan["segments"] = nonoverlap
        return plan


def _render_face_tracked_segment(source: Path, segment: dict, part: Path, width: int, height: int, log, grade: str = "", transition: str = "fade"):
    """Optional OpenCV face-aware crop; keeps a detected face inside the vertical/square frame."""
    import cv2
    import numpy as np
    cap=cv2.VideoCapture(str(source))
    if not cap.isOpened(): raise RuntimeError("OpenCV could not open source video")
    fps=cap.get(cv2.CAP_PROP_FPS) or 30.0
    fps=max(1.0,min(60.0,fps))
    cap.set(cv2.CAP_PROP_POS_MSEC,float(segment["start"])*1000)
    source_w=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); source_h=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    crop_w=min(source_w,int(source_h*width/height)); crop_h=min(source_h,int(source_w*height/width))
    cascade_path=cv2.data.haarcascades+"haarcascade_frontalface_default.xml"
    detector=cv2.CascadeClassifier(cascade_path)
    if detector.empty(): cap.release(); raise RuntimeError("OpenCV face detector is unavailable")
    tmp=part.with_suffix(".silent.mp4")
    writer=cv2.VideoWriter(str(tmp),cv2.VideoWriter_fourcc(*"mp4v"),fps,(width,height))
    if not writer.isOpened(): cap.release(); raise RuntimeError("OpenCV could not create temporary video")
    target_frames=max(1,int((float(segment["end"])-float(segment["start"]))*fps)); center_x=source_w/2; processed=0
    try:
        while processed<target_frames:
            ok,frame=cap.read()
            if not ok: break
            gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
            faces=detector.detectMultiScale(gray,scaleFactor=1.12,minNeighbors=5,minSize=(40,40))
            if len(faces):
                x,y,w,h=max(faces,key=lambda box:box[2]*box[3]); desired=x+w/2
                center_x=(center_x*0.72)+(desired*0.28)
            left=max(0,min(source_w-crop_w,int(center_x-crop_w/2)))
            top=max(0,min(source_h-crop_h,int((source_h-crop_h)/2)))
            crop=frame[top:top+crop_h,left:left+crop_w]
            writer.write(cv2.resize(crop,(width,height),interpolation=cv2.INTER_AREA)); processed+=1
    finally:
        cap.release(); writer.release()
    if processed<1: tmp.unlink(missing_ok=True); raise RuntimeError("No frames were available for face-aware reframing")
    clip_len=max(1.2,float(segment["end"])-float(segment["start"]))
    vf=grade or "null"
    if transition == "fade": vf += f",fade=t=in:st=0:d=0.18,fade=t=out:st={max(0.2,clip_len-0.18):.3f}:d=0.18"
    af=f"afade=t=in:st=0:d=0.12,afade=t=out:st={max(0.2,clip_len-0.12):.3f}:d=0.12"
    cmd=["ffmpeg","-y","-i",str(tmp),"-ss",str(segment["start"]),"-t",str(clip_len),"-i",str(source),"-map","0:v:0","-map","1:a:0?","-vf",vf]
    if _probe_video(source)["has_audio"]: cmd += ["-af",af,"-c:a","aac","-b:a","160k"]
    else: cmd += ["-an"]
    cmd += ["-c:v","libx264","-preset","veryfast","-crf","20","-r","30","-movflags","+faststart",str(part)]
    subprocess.run(cmd,check=True,capture_output=True,timeout=1200)
    tmp.unlink(missing_ok=True)
    log("Applied OpenCV face-aware framing to this timeline segment.")


def _replace_video_background(video_path: Path, background_path: Path, job_id: str, log):
    """Optional rembg foreground segmentation and custom-image compositing, preserving source audio."""
    import cv2
    import numpy as np
    from PIL import Image
    from rembg import new_session, remove
    cap=cv2.VideoCapture(str(video_path))
    if not cap.isOpened(): raise RuntimeError("Could not open video for background replacement")
    fps=cap.get(cv2.CAP_PROP_FPS) or 30.0; width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); height=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    bg=Image.open(background_path).convert("RGB").resize((width,height))
    bg_arr=np.asarray(bg).astype(np.float32)
    silent=OUT/f"{job_id}_background_silent.mp4"; final=OUT/f"{job_id}_background_final.mp4"
    writer=cv2.VideoWriter(str(silent),cv2.VideoWriter_fourcc(*"mp4v"),fps,(width,height))
    session=new_session(os.getenv("REMBG_MODEL","u2net")); count=0
    try:
        while True:
            ok,frame=cap.read()
            if not ok: break
            rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
            cutout=remove(Image.fromarray(rgb),session=session).convert("RGBA")
            fg=np.asarray(cutout).astype(np.float32)
            alpha=fg[:,:,3:4]/255.0
            composite=fg[:,:,:3]*alpha+bg_arr*(1-alpha)
            writer.write(cv2.cvtColor(np.clip(composite,0,255).astype(np.uint8),cv2.COLOR_RGB2BGR)); count+=1
            if count%150==0: log(f"Background segmentation processed {count} frames…")
    finally:
        cap.release(); writer.release()
    if not count: silent.unlink(missing_ok=True); raise RuntimeError("No frames were processed for background replacement")
    subprocess.run(["ffmpeg","-y","-i",str(silent),"-i",str(video_path),"-map","0:v:0","-map","1:a?","-c:v","libx264","-preset","veryfast","-crf","20","-c:a","aac","-b:a","160k","-shortest","-movflags","+faststart",str(final)],check=True,capture_output=True,timeout=3600)
    final.replace(video_path); silent.unlink(missing_ok=True)
    log("Replaced the original background using AI foreground segmentation and the supplied image.")


def _render_edit(path: Path, output: Path, segments: list[dict], has_audio: bool, log,
                 color_preset: str = "natural", export_preset: str = "vertical_1080", transition: str = "fade"):
    """Render an editable AI-selected timeline to a platform export preset."""
    import tempfile
    presets = {
        "vertical_1080": (1080, 1920, "8M"),
        "vertical_720": (720, 1280, "5M"),
        "square_1080": (1080, 1080, "8M"),
        "landscape_1080": (1920, 1080, "10M"),
    }
    width, height, bitrate = presets.get(export_preset, presets["vertical_1080"])
    color_filters = {
        "natural": "eq=contrast=1.03:saturation=1.04:brightness=0.005",
        "bright": "eq=contrast=1.05:saturation=1.12:brightness=0.035",
        "warm": "eq=contrast=1.04:saturation=1.08:brightness=0.015,colorbalance=rs=0.035:gs=0.008:bs=-0.025",
        "cinematic": "eq=contrast=1.12:saturation=0.92:brightness=-0.005",
    }
    grade = color_filters.get(color_preset, color_filters["natural"])
    with tempfile.TemporaryDirectory(prefix="ugc_edit_", dir=str(OUT)) as tmp:
        parts=[]
        for i, seg in enumerate(segments, 1):
            part=Path(tmp)/f"part_{i:02d}.mp4"
            log(f"Timeline clip {i}/{len(segments)}: {seg['start']:.1f}s–{seg['end']:.1f}s")
            if os.getenv("UGC_SMART_REFRAME", "false").lower() in {"1", "true", "yes", "on"}:
                try:
                    _render_face_tracked_segment(path, seg, part, width, height, log, grade, transition)
                    parts.append(part)
                    continue
                except Exception as face_error:
                    log(f"Face-aware framing fell back to center crop: {str(face_error)[:120]}")
            if width / height < 1:
                fit=f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"
            elif width == height:
                fit=f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"
            else:
                fit=f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black"
            vf=f"{fit},fps=30,setsar=1,{grade}"
            if transition == "fade":
                clip_len=max(1.2, float(seg["end"])-float(seg["start"]))
                vf += f",fade=t=in:st=0:d=0.18,fade=t=out:st={max(0.2,clip_len-0.18):.3f}:d=0.18"
            cmd=["ffmpeg", "-y", "-ss", str(seg["start"]), "-i", str(path), "-t", str(seg["end"]-seg["start"]),
                 "-map", "0:v:0", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
            if has_audio:
                clip_len=max(1.2, float(seg["end"])-float(seg["start"]))
                cmd += ["-map", "0:a:0?", "-af", f"aresample=async=1:first_pts=0,afade=t=in:st=0:d=0.12,afade=t=out:st={max(0.2,clip_len-0.12):.3f}:d=0.12", "-c:a", "aac", "-b:a", "160k"]
            else:
                cmd += ["-an"]
            cmd += ["-movflags", "+faststart", str(part)]
            subprocess.run(cmd, check=True, capture_output=True, timeout=900)
            parts.append(part)
        listing=Path(tmp)/"concat.txt"
        listing.write_text("".join(f"file '{x.as_posix()}'\n" for x in parts), encoding="utf-8")
        subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listing), "-c:v", "libx264", "-preset", "veryfast",
                        "-b:v", bitrate, "-maxrate", bitrate, "-bufsize", str(int(bitrate[:-1])*2)+"M", "-c:a", "aac", "-b:a", "160k",
                        "-movflags", "+faststart", str(output)], check=True, capture_output=True, timeout=1200)
        log(f"Exported {width}×{height}, 30 fps, H.264/AAC ({export_preset}); applied {color_preset} grade and clip fades.")


def _burn_subtitles(video_path: Path, subtitle_path: Path, job_id: str, log, vtt: bool = False):
    """Burn timed subtitle cues into the video; uses FFmpeg subtitle renderer."""
    import tempfile
    if not subtitle_path.is_file() or subtitle_path.stat().st_size == 0:
        return False
    with tempfile.TemporaryDirectory(prefix="ugc_subs_", dir=str(OUT)) as tmp:
        rendered=Path(tmp)/"subtitled.mp4"
        source=str(subtitle_path.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
        style="FontName=Arial,FontSize=20,PrimaryColour=&H00FFFFFF,OutlineColour=&H80000000,BorderStyle=3,Outline=1,Shadow=0,Alignment=2,MarginV=150,Bold=1"
        subprocess.run(["ffmpeg", "-y", "-i", str(video_path), "-vf", f"subtitles='{source}':force_style='{style}'", "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "copy", "-movflags", "+faststart", str(rendered)], check=True, capture_output=True, timeout=900)
        rendered.replace(video_path)
    log("Burned timed, styled subtitles into the video.")
    return True


def _transcribe_upload(video_path: Path, job_id: str, log):
    """Optional local faster-whisper transcription; gracefully reports missing optional dependency."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        log("Speech transcription is not installed. Install optional AI extras to enable Whisper subtitles.")
        return None
    audio=OUT/f"{job_id}_transcription.wav"
    srt=OUT/f"{job_id}_captions.srt"
    try:
        subprocess.run(["ffmpeg", "-y", "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000", str(audio)], check=True, capture_output=True, timeout=600)
        model=WhisperModel(os.getenv("WHISPER_MODEL", "base"), device=os.getenv("WHISPER_DEVICE", "cpu"), compute_type=os.getenv("WHISPER_COMPUTE_TYPE", "int8"))
        segments, _ = model.transcribe(str(audio), word_timestamps=True, vad_filter=True)
        def stamp(seconds):
            ms=max(0, int(seconds*1000)); h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); sec,ms=divmod(ms,1000)
            return f"{h:02}:{m:02}:{sec:02},{ms:03}"
        cues=[]; index=1
        for seg in segments:
            words=getattr(seg, "words", None) or []
            if words:
                # Group words into readable 3–6 word subtitle cards with word-level timing.
                for offset in range(0, len(words), 5):
                    chunk=words[offset:offset+5]
                    text="".join(w.word for w in chunk).strip()
                    if text: cues.append(f"{index}\n{stamp(chunk[0].start)} --> {stamp(chunk[-1].end)}\n{text}\n"); index+=1
            elif (seg.text or "").strip():
                cues.append(f"{index}\n{stamp(seg.start)} --> {stamp(seg.end)}\n{seg.text.strip()}\n"); index+=1
        srt.write_text("\n".join(cues), encoding="utf-8")
        log(f"Whisper transcribed the uploaded audio into {len(cues)} timed subtitle cues.")
        return srt if cues else None
    finally:
        audio.unlink(missing_ok=True)


def _apply_hook_cta(video_path: Path, hook: str, cta: str, job_id: str, log):
    """Burn a brief AI-written hook and CTA onto the edited clip when drawtext is available."""
    hook, cta = str(hook or "").strip()[:90], str(cta or "").strip()[:70]
    if not hook and not cta:
        return
    import tempfile
    with tempfile.TemporaryDirectory(prefix="ugc_titles_", dir=str(OUT)) as tmp:
        tmp_path = Path(tmp)
        filters=[]
        def add_overlay(text, name, y_expr, enable):
            if not text: return
            text_file=tmp_path/f"{name}.txt"
            text_file.write_text(text, encoding="utf-8")
            safe_path=str(text_file.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
            filters.append(f"drawtext=textfile='{safe_path}':fontcolor=white:fontsize=54:font='Arial':box=1:boxcolor=black@0.48:boxborderw=18:x=(w-text_w)/2:y={y_expr}:enable='{enable}'")
        duration=_probe_video(video_path)["duration"]
        add_overlay(hook, "hook", "h*0.12", "between(t,0,3.2)")
        add_overlay(cta, "cta", "h*0.82", f"between(t,{max(0,duration-3.2):.3f},{duration:.3f})")
        if not filters: return
        rendered=tmp_path/"titled.mp4"
        try:
            subprocess.run(["ffmpeg", "-y", "-i", str(video_path), "-vf", ",".join(filters), "-map", "0:v:0", "-map", "0:a?",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "copy", "-movflags", "+faststart", str(rendered)],
                           check=True, capture_output=True, timeout=600)
            rendered.replace(video_path)
            log("Burned the AI hook and call-to-action overlays into the edited video.")
        except Exception as exc:
            log(f"AI text overlays were skipped; the edited video is still usable. Reason: {str(exc)[:160]}")


def _merge_source_clips(paths: list[Path], output: Path, log):
    """Normalize several uploads to one edit source so the AI can build a single timeline."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="ugc_sources_", dir=str(OUT)) as tmp:
        normalized=[]
        for i, source in enumerate(paths, 1):
            part=Path(tmp)/f"source_{i:02d}.mp4"
            log(f"Preparing source clip {i}/{len(paths)} for the shared timeline.")
            source_meta=_probe_video(source)
            cmd=["ffmpeg", "-y", "-i", str(source)]
            if not source_meta["has_audio"]:
                cmd += ["-f", "lavfi", "-t", str(source_meta["duration"]), "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
                maps=["-map", "0:v:0", "-map", "1:a:0"]
            else:
                maps=["-map", "0:v:0", "-map", "0:a:0"]
            cmd += maps + ["-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(part)]
            subprocess.run(cmd, check=True, capture_output=True, timeout=1200)
            normalized.append(part)
        listing=Path(tmp)/"sources.txt"
        listing.write_text("".join(f"file '{x.as_posix()}'\n" for x in normalized), encoding="utf-8")
        subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(output)], check=True, capture_output=True, timeout=1200)
    return output


def run_upload_job(job: dict):
    """Analyse one or more uploaded clips, build a creative timeline, edit and export a UGC video."""
    def persist(): store.save_job(job, "video")
    normalized = None
    try:
        job["status"] = "checking"; persist()
        source_paths=[Path(x) for x in (job.get("source_videos") or [job.get("video") or ""]) if x]
        if not source_paths or any(not p.is_file() for p in source_paths): raise RuntimeError("One or more uploaded source videos are missing.")
        if not shutil.which("ffmpeg"): raise RuntimeError("FFmpeg is required for AI footage editing.")
        merged=OUT/f"{job['id']}_source_merged.mp4"
        source=_merge_source_clips(source_paths, merged, lambda m: (job.setdefault("log", []).append(m), persist()))
        job["source_video"] = str(source)
        meta = _probe_video(source)
        presenter = PRESENTER_PROFILES.get(job.get("presenter", "friendly_creator"), PRESENTER_PROFILES["friendly_creator"])
        brief = (job.get("idea", "") + "\nPresenter/creator style: " + presenter).strip()
        edit_plan = _analyse_footage(source, meta, brief, lambda m: (job.setdefault("log", []).append(m), persist()))
        edit_plan.setdefault("color_preset", job.get("color_preset", "natural"))
        edit_plan.setdefault("export_preset", job.get("export_preset", "vertical_1080"))
        edit_plan.setdefault("transition", job.get("transition", "fade"))
        normalized = OUT / f"{job['id']}_edited.mp4"
        job["status"] = "rendering"; job["edit_plan"] = edit_plan; persist()
        _render_edit(source, normalized, edit_plan["segments"], meta["has_audio"], lambda m: (job.setdefault("log", []).append(m), persist()),
                     edit_plan.get("color_preset", "natural"), edit_plan.get("export_preset", "vertical_1080"), edit_plan.get("transition", "fade"))
        background_path=Path(job.get("background_image") or "")
        if background_path.is_file():
            try: _replace_video_background(normalized, background_path, job["id"], lambda m: (job.setdefault("log", []).append(m), persist()))
            except Exception as bg_error: raise RuntimeError(f"Background replacement failed: {str(bg_error)[:220]}") from bg_error
        _apply_hook_cta(normalized, edit_plan.get("hook", ""), edit_plan.get("cta", ""), job["id"], lambda m: (job.setdefault("log", []).append(m), persist()))
        if job.get("add_voiceover", False):
            narration = _json("Write a natural, truthful UGC voiceover for this edited video. Use only the creator brief and visible-content summary; never invent product facts, claims, testimonials or results. Keep it concise and conversational, suitable for the actual edited duration. Return ONLY JSON {\"voiceover\":\"...\"}.\nBrief: " + str(job.get("idea") or "") + "\nVisible content: " + str(edit_plan.get("captions_context") or edit_plan.get("creative_direction") or ""))
            voice_text=str(narration.get("voiceover") or "").strip()
            if voice_text:
                _add_voiceover(normalized, voice_text, job["id"], lambda m: (job.setdefault("log", []).append(m), persist()), {**(job.get("voice_settings") or {}), "burn_subtitles": bool(job.get("burn_subtitles", True))})
                edit_plan["voiceover"] = voice_text
        if job.get("burn_subtitles", True) and not job.get("add_voiceover", False):
            subtitle_file=_transcribe_upload(normalized, job["id"], lambda m: (job.setdefault("log", []).append(m), persist()))
            if subtitle_file:
                try: _burn_subtitles(normalized, subtitle_file, job["id"], lambda m: (job.setdefault("log", []).append(m), persist()))
                finally: subtitle_file.unlink(missing_ok=True)
        job["video"] = str(normalized)
        context = (job.get("idea") or "") + "\nAI visual summary: " + str(edit_plan.get("captions_context") or edit_plan.get("creative_direction") or "")
        caption_result = {"captions": {}}
        try: caption_result = captions_for(context)
        except Exception as caption_error: job.setdefault("log", []).append(f"The edited video is ready, but AI caption drafting failed: {str(caption_error)[:180]}")
        job["plan"] = {"title": str(edit_plan.get("title") or "AI-edited UGC video")[:70], "hook": str(edit_plan.get("hook") or ""),
                       "cta": str(edit_plan.get("cta") or ""), "edit_plan": edit_plan, **caption_result}
        job["status"] = "ready"; persist(); store.finish_render(job["id"], True)
        creator_settings = store.get_json_setting("creator", {"auto_delete_raw": False})
        if creator_settings.get("auto_delete_raw"):
            for source_path in source_paths: source_path.unlink(missing_ok=True)
            job["source_videos"]=[]
            job.setdefault("log", []).append("Raw uploaded source clips deleted after successful AI edit, as requested in Settings.")
            persist()
    except Exception as e:
        if normalized: Path(normalized).unlink(missing_ok=True)
        job["status"], job["error"] = "failed", str(e)[:400]
        store.finish_render(job["id"], False); persist()
        if job.get("queue_post_id"): store.set_status(int(job["queue_post_id"]), "failed", error=str(e)[:300])
    try: _notify_owner(job)
    except Exception as mail_error: job.setdefault("log",[]).append(f"Email notification failed: {str(mail_error)[:160]}"); persist()


def rerender_upload_job(job: dict):
    """Render an approved user-edited timeline without repeating expensive AI analysis."""
    def persist(): store.save_job(job, "video")
    try:
        source=Path(job.get("source_video") or "")
        if not source.is_file(): raise RuntimeError("The original merged source is unavailable; re-upload footage before revising this timeline.")
        plan=job.get("edit_plan") or {}
        meta=_probe_video(source)
        output=OUT/f"{job['id']}_edited.mp4"
        job["status"]="rendering"; persist()
        _render_edit(source, output, plan.get("segments", []), meta["has_audio"], lambda m: (job.setdefault("log", []).append(m), persist()),
                     plan.get("color_preset", "natural"), plan.get("export_preset", "vertical_1080"), plan.get("transition", "fade"))
        background_path=Path(job.get("background_image") or "")
        if background_path.is_file(): _replace_video_background(output, background_path, job["id"], lambda m: (job.setdefault("log", []).append(m), persist()))
        _apply_hook_cta(output, plan.get("hook", ""), plan.get("cta", ""), job["id"], lambda m: (job.setdefault("log", []).append(m), persist()))
        if job.get("add_voiceover") and plan.get("voiceover"):
            _add_voiceover(output, str(plan["voiceover"]), job["id"], lambda m: (job.setdefault("log", []).append(m), persist()), {**(job.get("voice_settings") or {}), "burn_subtitles": bool(job.get("burn_subtitles", True))})
        elif job.get("burn_subtitles", True):
            subtitle_file=_transcribe_upload(output, job["id"], lambda m: (job.setdefault("log", []).append(m), persist()))
            if subtitle_file:
                try: _burn_subtitles(output, subtitle_file, job["id"], lambda m: (job.setdefault("log", []).append(m), persist()))
                finally: subtitle_file.unlink(missing_ok=True)
        job["video"]=str(output); job["status"]="ready"; job.pop("error", None); persist()
    except Exception as exc:
        job["status"]="failed"; job["error"]=str(exc)[:400]; persist()

