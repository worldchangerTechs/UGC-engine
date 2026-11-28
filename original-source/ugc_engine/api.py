"""Run: uvicorn ugc_engine.api:app --port 8080   (serves the web UI from ./static)"""
import os, threading, uuid
from pathlib import Path
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from . import config, photos, store, studio

TOKEN = os.getenv("APP_TOKEN", "")
JOBS: dict[str, dict] = {}   # in memory: run a single instance, or move to a database
app = FastAPI()

def auth(x_token: str = Header(""), t: str = Query("")):
    if not TOKEN or (x_token or t) != TOKEN:
        raise HTTPException(401, "Bad or missing token")

class JobIn(BaseModel):
    idea: str
    auto_post: bool = False
    provider: str = "veo"
    platforms: list[str] = ["tiktok"]

def _platforms(p):
    p = [x for x in p if x in studio.ALLOWED]
    if not p: raise HTTPException(400, "Pick at least one platform")
    return p

class PhotoIn(BaseModel):
    idea: str
    shots: int = 6
    refine: bool = True

SETS_PER_DAY = int(os.getenv("PHOTOSETS_PER_DAY", "5"))

@app.post("/api/photosets", dependencies=[Depends(auth)])
def create_photos(body: PhotoIn):
    if not body.idea.strip(): raise HTTPException(400, "Idea is empty")
    if store.sets_today() >= SETS_PER_DAY:
        raise HTTPException(429, f"Daily limit of {SETS_PER_DAY} photo sets reached. It resets at midnight UTC.")
    job = {"id": "p" + uuid.uuid4().hex[:9], "kind": "photos", "idea": body.idea.strip(), "shots": body.shots,
           "refine": body.refine, "status": "queued", "log": []}
    JOBS[job["id"]] = job
    store.log_render(job["id"])
    threading.Thread(target=photos.run_photo_job, args=(job,), daemon=True).start()
    return {"id": job["id"]}

@app.get("/api/photosets/{jid}/image/{n}", dependencies=[Depends(auth)])
def photo(jid: str, n: int, download: bool = False):
    j = JOBS.get(jid)
    f = Path(j["dir"]) / f"{n:02d}.png" if j and j.get("dir") else None
    if not f or not f.exists(): raise HTTPException(404)
    return FileResponse(f, media_type="image/png", filename=f"{jid}_{n:02d}.png" if download else None)

@app.get("/api/photosets/{jid}/zip", dependencies=[Depends(auth)])
def photo_zip(jid: str):
    j = JOBS.get(jid)
    z = Path(j["dir"] + ".zip") if j and j.get("dir") else None
    if not z or not z.exists(): raise HTTPException(404)
    return FileResponse(z, media_type="application/zip", filename=f"{jid}_photos.zip")

@app.get("/api/config", dependencies=[Depends(auth)])
def cfg():
    return {"dry_run": config.DRY_RUN, "target": studio.TARGET, "per_day": studio.PER_DAY,
            "left_today": max(0, studio.PER_DAY - store.renders_today()),
            "sets_left": max(0, SETS_PER_DAY - store.sets_today()),
            "providers": [p for p, k in (("veo", "GOOGLE_API_KEY"), ("hailuo", "FAL_KEY")) if os.getenv(k)],
            "platforms": studio.ALLOWED}

@app.post("/api/jobs", dependencies=[Depends(auth)])
def create(body: JobIn):
    if not body.idea.strip(): raise HTTPException(400, "Idea is empty")
    if body.provider not in ("veo", "hailuo"): raise HTTPException(400, "Unknown provider")
    if store.renders_today() >= studio.PER_DAY:
        raise HTTPException(429, f"Daily limit of {studio.PER_DAY} generated videos reached. It resets at midnight UTC.")
    job = {"id": uuid.uuid4().hex[:10], "idea": body.idea.strip(), "auto_post": body.auto_post,
           "provider": body.provider, "platforms": _platforms(body.platforms), "status": "queued", "log": []}
    JOBS[job["id"]] = job
    threading.Thread(target=studio.run_job, args=(job,), daemon=True).start()
    return {"id": job["id"]}

@app.post("/api/jobs/upload", dependencies=[Depends(auth)])
async def upload(idea: str = Form(""), auto_post: bool = Form(False), platforms: str = Form("tiktok"),
                 file: UploadFile = File(...)):
    jid = uuid.uuid4().hex[:10]
    dest = studio.OUT / f"{jid}.mp4"; dest.write_bytes(await file.read())
    job = {"id": jid, "idea": idea.strip(), "auto_post": auto_post, "platforms": _platforms(platforms.split(",")),
           "status": "queued", "log": [], "video": str(dest), "uploaded": True}
    JOBS[jid] = job
    threading.Thread(target=studio.run_upload_job, args=(job,), daemon=True).start()
    return {"id": jid}

@app.get("/api/jobs/{jid}", dependencies=[Depends(auth)])
def get(jid: str):
    if jid not in JOBS: raise HTTPException(404)
    return {k: v for k, v in JOBS[jid].items() if k not in ("video", "dir")} | {"has_video": "video" in JOBS[jid]}

@app.get("/api/jobs/{jid}/video", dependencies=[Depends(auth)])
def video(jid: str, download: bool = False):
    j = JOBS.get(jid)
    if not j or "video" not in j: raise HTTPException(404)
    return FileResponse(j["video"], media_type="video/mp4", filename=f"{jid}.mp4" if download else None)

@app.post("/api/jobs/{jid}/post", dependencies=[Depends(auth)])
def post(jid: str):
    j = JOBS.get(jid)
    if not j or "video" not in j: raise HTTPException(404)
    j["post"] = studio.post(Path(j["video"]), j.get("plan", {}), j["platforms"]); j["status"] = "posted"
    return j["post"]

app.mount("/", StaticFiles(directory=Path(__file__).parent.parent / "static", html=True), name="ui")
