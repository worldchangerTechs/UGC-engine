"""Idea -> consistent set of photos from different camera angles, for Veo / Flow
('Ingredients to Video' takes up to 3 reference images; 'Frames to Video' takes a first and last frame)."""
import json, os, shutil, time
from pathlib import Path
from google.genai import types
from .studio import _c, _json, make_plan, OUT

IMAGE_MODEL = os.getenv("IMAGE_MODEL", "gemini-2.5-flash-image")   # check Google's docs for the newest image model
ANGLES = ["wide establishing shot at eye level", "medium shot at eye level", "tight close-up with shallow depth of field",
          "low angle hero shot looking up", "high angle looking down", "side profile, three-quarter view",
          "over-the-shoulder shot", "macro detail shot"]

SHOTS = """You are a cinematographer preparing reference photos for an AI video model (Veo / Google Flow).
Return ONLY JSON:
{"look":str,"shots":[{"angle":str,"prompt":str,"note":str}],"ingredients":[int,int,int],"first_frame":int,"last_frame":int,"video_prompt":str}
Rules:
- "look" locks the visual identity: subject appearance, outfit, setting, color palette, lighting, lens and film style.
- Make exactly N shots using different angles from this list (each at most once): """ + "; ".join(ANGLES) + """.
- Each shot prompt repeats the key identity words from "look" and changes only camera angle, framing and pose. Vertical 9:16.
- No real people, brands, logos, copyrighted characters or on-image text.
- "ingredients": indices (0-based) of the 3 shots that best define subject, setting and style together.
- "first_frame" and "last_frame": indices of two shots that make a natural start and end of a single 8-second move.
- "video_prompt": ready to paste into Flow or Veo with those images. Describe the motion, the camera move between the
  angles, ambient sound and any spoken line in quotes. Refer to the subject, never to image numbers."""

def _gen_image(prompt: str, ref: bytes | None = None) -> bytes:
    parts = [prompt] if ref is None else [types.Part.from_bytes(data=ref, mime_type="image/png"),
        "Keep the same subject, outfit, setting, palette, lighting and style as the reference image. " + prompt]
    last = None
    for attempt in range(4):
        for mods in (["IMAGE"], ["TEXT", "IMAGE"]):
            try:
                try:
                    conf = types.GenerateContentConfig(response_modalities=mods, image_config=types.ImageConfig(aspect_ratio="9:16"))
                except Exception:
                    conf = types.GenerateContentConfig(response_modalities=mods)
                r = _c().models.generate_content(model=IMAGE_MODEL, contents=parts, config=conf)
                for cand in r.candidates or []:
                    for p in (cand.content.parts or []):
                        if getattr(p, "inline_data", None) and p.inline_data.data:
                            return p.inline_data.data
                last = RuntimeError("No image returned (it may have been blocked by a safety filter).")
            except Exception as e:
                last = e
                if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                    break          # rate limited: wait and retry
        time.sleep(15 * (attempt + 1))
    raise last

def run_photo_job(job: dict):
    def persist():
        from . import store
        store.save_job(job, "photos")
    def log(message):
        job.setdefault("log", []).append(str(message)); persist()
    try:
        n = max(3, min(8, int(job.get("shots", 6))))
        job["status"] = "planning"; persist()
        context = job["idea"]
        if job.get("refine", True):
            res = make_plan(job["idea"], log, job.get("persona")); job.update({k: res[k] for k in ("history", "score", "passed")})
            context = json.dumps(res["plan"])
        plan = _json(SHOTS + f"\n\nN = {n}\n\nIdea / plan:\n{context}")
        shots = plan["shots"][:n]
        d = OUT / "photos" / job["id"]; d.mkdir(parents=True, exist_ok=True); job["dir"] = str(d)
        job["status"] = "rendering"; persist()
        images, hero = [], None
        for i, s in enumerate(shots):
            log(f"Photo {i + 1} of {len(shots)}: {s.get('angle', '')}")
            png = _gen_image(f"{plan['look']}. {s['prompt']}", ref=hero)
            hero = hero or png           # the first photo anchors the look of every later angle
            f = d / f"{i + 1:02d}.png"; f.write_bytes(png)
            images.append({"n": i + 1, "angle": s.get("angle", ""), "note": s.get("note", "")})
            job["images"] = list(images); persist()
        k = len(images)
        ing = [x + 1 for x in plan.get("ingredients", [0, 1, 2]) if isinstance(x, int) and 0 <= x < k][:3]
        job.update(ingredients=ing, first_frame=min(max(int(plan.get("first_frame", 0)), 0), k - 1) + 1,
                   last_frame=min(max(int(plan.get("last_frame", k - 1)), 0), k - 1) + 1,
                   video_prompt=plan.get("video_prompt", ""))
        (d / "video_prompt.txt").write_text(job["video_prompt"])
        shutil.make_archive(str(d), "zip", d)
        job["status"] = "done"; persist()
        from . import store
        store.finish_photoset(job["id"], True)
    except Exception as e:
        from . import store
        store.finish_photoset(job["id"], False)
        job["status"], job["error"] = "failed", str(e)[:400]
        persist()
