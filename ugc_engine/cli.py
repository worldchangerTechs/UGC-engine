"""python -m ugc_engine.cli create | learn | publish | list | approve ID | approve-all | reject ID"""
import argparse, asyncio, uuid
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from . import config, store
from .agents import create_pipeline, learn_pipeline
from .tools import publisher

APP = "ugc_engine"

async def run(agent, prompt: str):
    svc = InMemorySessionService()
    sid, uid = str(uuid.uuid4()), "owner"
    await svc.create_session(app_name=APP, user_id=uid, session_id=sid, state={
        "niche": config.NICHE, "platforms": ", ".join(config.PLATFORMS),
        "brand_voice": config.BRAND_VOICE, "posts_per_cycle": config.POSTS_PER_CYCLE,
        "learnings": store.get_learnings(), "qa_feedback": "none",
        "trends": "", "briefs": "", "drafts": "", "analysis": "",
    })
    runner = Runner(agent=agent, app_name=APP, session_service=svc)
    msg = types.Content(role="user", parts=[types.Part(text=prompt)])
    async for ev in runner.run_async(user_id=uid, session_id=sid, new_message=msg):
        if ev.is_final_response() and ev.content and ev.content.parts:
            print(f"[{ev.author}] {ev.content.parts[0].text[:400]}\n")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["create", "learn", "publish", "list", "approve", "approve-all", "reject", "daily"])
    ap.add_argument("id", nargs="?", type=int)
    a = ap.parse_args()
    if a.cmd == "create":
        asyncio.run(run(create_pipeline, "Run today's content cycle."))
    elif a.cmd == "learn":
        asyncio.run(run(learn_pipeline, "Analyze recent performance."))
    elif a.cmd == "publish":
        print(publisher.publish_due())
    elif a.cmd == "list":
        for p in store.list_posts():
            print(p["id"], p["status"], p["platform"], p["scheduled_for"], p["caption"][:70].replace("\n", " "))
    elif a.cmd == "approve":
        store.set_status(a.id, "approved")
    elif a.cmd == "reject":
        store.set_status(a.id, "rejected")
    elif a.cmd == "daily":
        import os, uuid, shutil
        from . import studio
        provider = os.getenv("DAILY_PROVIDER", "veo")
        plats = [x.strip() for x in os.getenv("POST_PLATFORMS", "tiktok,youtube,facebook,instagram").split(",") if x.strip()]
        creator = store.get_json_setting("creator", {"max_daily_posts": 3, "brand_voice": config.BRAND_VOICE, "persona_prompt": ""})
        daily_cap = min(studio.PER_DAY, int(creator.get("max_daily_posts", 3)))
        if not os.getenv("GOOGLE_API_KEY") or not os.getenv("FIRECRAWL_API_KEY"):
            raise SystemExit("DAILY requires GOOGLE_API_KEY and FIRECRAWL_API_KEY in .env")
        if provider == "hailuo" and not os.getenv("FAL_KEY"):
            raise SystemExit("DAILY_PROVIDER=hailuo requires FAL_KEY in .env")
        if not shutil.which("ffmpeg"):
            raise SystemExit("FFmpeg is required and must be available on PATH")
        attempts = 0
        max_attempts = max(1, daily_cap * 3)
        while store.renders_today() < daily_cap and attempts < max_attempts:
            jid = uuid.uuid4().hex[:10]
            if not store.reserve_render(jid, daily_cap): break
            attempts += 1
            try:
                idea = studio.pick_idea()
                job = {"id": jid, "kind": "video", "idea": idea, "provider": provider, "platforms": plats,
                       "auto_post": False, "status": "queued", "log": [], "source": "cli-daily",
                       "persona": "\n".join([creator.get("brand_voice", config.BRAND_VOICE), creator.get("persona_prompt", ""), "Creator learnings:\n" + store.get_learnings(8)]),
                       "created_at": store.now()}
                store.save_job(job, "video")
                print("Idea:", job["idea"]); studio.run_job(job)
                print(job["status"], job.get("history"), job.get("post") or job.get("error"))
            except Exception as exc:
                store.finish_render(jid, False)
                print("Daily draft attempt failed:", str(exc)[:300])
        if attempts >= max_attempts and store.renders_today() < daily_cap:
            print(f"Stopped after {max_attempts} attempts to avoid an endless failure loop.")
    elif a.cmd == "approve-all":
        for p in store.list_posts("pending"):
            store.set_status(p["id"], "approved")

if __name__ == "__main__":
    main()
