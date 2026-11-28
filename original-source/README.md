# UGC Engine

Multi-agent pipeline (Google ADK) that scouts trends, writes UGC content, gates it
through QA, queues it for your approval, posts via Upload-Post, then learns from results.

## Agents
create_pipeline (Sequential): trend_scout -> strategist -> [creator <-> qa loop, max 3] -> queuer
learn_pipeline  (Sequential): analyst -> optimizer (writes learnings the next cycle reads)
Publishing is plain code (tools/publisher.py), not an LLM, so posting is deterministic.

## Setup
    python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env   # fill in keys; leave DRY_RUN=true at first

## Daily loop
    python -m ugc_engine.cli create        # scout, write, QA, queue
    python -m ugc_engine.cli list          # review the queue
    python -m ugc_engine.cli approve 1     # or approve-all / reject 2
    python -m ugc_engine.cli publish       # posts approved items that are due
    python -m ugc_engine.cli learn         # analyze results, store learnings

## Scheduling (Google Cloud)
Build the Dockerfile, deploy as three Cloud Run Jobs (args: create / learn / publish),
trigger with Cloud Scheduler: create daily, publish hourly, learn daily.
SQLite is fine locally; on Cloud Run mount a volume or swap store.py for Firestore/Cloud SQL.

## Before going live
- Check the Firecrawl and Upload-Post endpoints in tools/ against their current docs.
- Media is NOT generated yet: the creator outputs a media_prompt. Add an image/video
  generation step (e.g. a tool that fills media_url) or film it yourself.
- Keep AUTO_APPROVE=false until output quality is proven. Keep the AI disclosure on.

## Studio: idea -> video -> TikTok
    pip install -r requirements.txt && sudo apt install ffmpeg
    uvicorn ugc_engine.api:app --port 8080     # open http://localhost:8080
You type an idea; the engine writes a Veo-ready plan, runs the viral check and revises until it
scores >= VIRAL_TARGET (default 90, up to MAX_REVISIONS rounds), renders each ~8s scene with Veo,
stitches them with ffmpeg, then lets you download the MP4 or posts it to TikTok through Upload-Post
(automatically if "Auto-post" is on). Set APP_TOKEN: anyone with it can post to your accounts.
- DRY_RUN=true (default) never posts. Set false when ready.
- The score is an estimate from craft rules, not a prediction. 90 does not mean a 90% chance of going viral.
- Jobs live in memory: deploy one instance and mount storage for OUTPUT_DIR (Cloud Run: max-instances=1).
- Veo costs money per second of video. Check pricing and your quota before running loops.
- Turn on TikTok's AI-generated content label for these posts.

## Providers, platforms, cost (read this)
- Veo 3.1 through the Gemini API has NO free tier; every successful clip is billed per second
  (roughly $0.05 to $0.60 per second depending on variant, so an 8s clip is about $0.40 to $4.80).
  Use a cheaper variant (Lite/Fast) via VIDEO_MODEL, keep MAX_SCENES=1, and VIDEOS_PER_DAY is a hard cap.
- Google Flow and the Hailuo web app have free daily/trial credits but no automation API.
  Free route: make the clip there, then use "I already have a video" in the UI to caption and post it.
- Hailuo (MiniMax) is a video generator, not a place to post. It is wired in as a second generator via fal.ai.
- `python -m ugc_engine.cli daily` picks a trending idea, creates up to VIDEOS_PER_DAY videos and posts them.
  Schedule it once a day (Cloud Scheduler -> Cloud Run Job).
- Instagram Reels, YouTube and Facebook Pages each have their own requirements in Upload-Post; connect them first
  and verify the field names in publisher/studio.post against its docs before turning DRY_RUN off.

## Photo sets for Veo / Flow
`POST /api/photosets` (or the "Photo set" tab) turns an idea into 3-8 photos of one subject from different camera
angles, plus a ready-to-paste video prompt and a suggested use:
- Flow "Ingredients to Video": attach up to 3 reference images (the suggested ingredients) and paste the prompt.
- Flow "Frames to Video": use the suggested first and last frame (results vary; bridging two frames can fail).
The first photo anchors the look; later angles are generated with it as a reference so the subject stays consistent.
Image generation is billed per image on the Gemini API (check current pricing; a free tier with tight rate limits may apply).
