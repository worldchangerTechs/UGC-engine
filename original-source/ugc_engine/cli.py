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
    ap.add_argument("cmd", choices=["create", "learn", "publish", "list", "approve", "approve-all", "reject", "daily", "text2video"])

    ap.add_argument("id", nargs="?", type=str, help="ID for approve/reject commands")
    ap.add_argument("text", nargs=argparse.REMAINDER, help="Text prompt for text2video command")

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
        import os, uuid
        from . import studio
        provider = os.getenv("DAILY_PROVIDER", "veo")
        plats = [x for x in os.getenv("POST_PLATFORMS", "tiktok,youtube,facebook,instagram").split(",") if x]
        # Run a single job regardless of render count
        job = {"id": uuid.uuid4().hex[:10], "idea": studio.pick_idea(), "provider": provider, "platforms": plats,
               "auto_post": os.getenv("DAILY_AUTO_POST", "true").lower() == "true", "status": "queued", "log": []}
        print("Idea:", job["idea"])
        studio.run_job(job)
        print(job["status"], job.get("history"), job.get("post") or job.get("error"))
        print("[daily] Video generated at:", job.get("video"))

    elif a.cmd == "approve-all":
        for p in store.list_posts("pending"):
            store.set_status(p["id"], "approved")
    elif a.cmd == "text2video":
        import os, uuid
        from . import studio
        # Combine id (if present) and remaining text as the prompt
        parts = []
        if a.id:
            parts.append(a.id)
        if a.text:
            parts.extend(a.text)
        prompt = " ".join(parts).strip()


        if not prompt:
            print("[text2video] No prompt provided. Usage: cli text2video <prompt>")
        else:
            job = {"id": uuid.uuid4().hex[:10], "idea": prompt, "provider": os.getenv("DAILY_PROVIDER", "veo"), "platforms": [], "auto_post": False, "status": "queued", "log": []}
            print("[text2video] Prompt:", prompt)
            studio.run_job(job)
            print("[text2video] Video generated:", job.get("video"), job.get("status"))
        for p in store.list_posts("pending"):
            store.set_status(p["id"], "approved")

if __name__ == "__main__":
    main()
