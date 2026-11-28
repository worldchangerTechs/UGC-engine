# UGC Engine — Stitch-integrated application

This build keeps the three original Google Stitch exports as the design source and connects them to the FastAPI engine. The original Stitch HTML exports are preserved byte-for-byte in `stitch-source/`.

## Frontend pages

| Route | Screen | Purpose |
|---|---|---|
| `/` | Original Stitch Create | Script scoring, AI UGC generation, AI footage editing, photo-set generation and draft queue hand-off |
| `/settings.html` | Original Stitch Settings | Creator persona, voice, niche, safety settings and server/provider status |
| `/autopilot.html` | Original Stitch Autopilot | Local-time schedule, daily target, quality threshold, provider, niche, run-now and run history |
| `/videos.html` | Extension using the same Stitch design tokens | Persistent video library, photo-set history and publishing queue |
| `/analytics.html` | Extension using the same Stitch design tokens | Real job outcomes, available publisher metrics, trend research and AI-agent workflows |

The three original exports are in `stitch-source/create-original.html`, `stitch-source/settings-original.html` and `stitch-source/autopilot-original.html`. Their full ZIP contents (`code.html`, `screen.png` and `DESIGN.md`) are also retained under the matching `stitch-source/` subfolders. The original UGC Engine source is preserved under `original-source/` for rollback/reference. They are unchanged from the supplied ZIPs. The pages in `static/` add real interactions and backend integration while retaining the supplied visual language: Inter typography, indigo/amber/emerald accents, slate surfaces, rounded cards and the original sidebar structure.

## Install on Windows

Use Python 3.11 or newer. Install FFmpeg separately and ensure both `ffmpeg` and `ffprobe` are on your PATH; AI footage analysis and multi-scene video assembly use them.

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned  # only if PowerShell blocks local scripts
.\scripts\setup_windows.ps1
.\.venv\Scripts\Activate.ps1
python scripts/preflight.py
python scripts/smoke_test.py
python scripts/ai_editing_smoke_test.py
python scripts/media_matrix_smoke_test.py
python scripts/frontend_route_audit.py
```

After entering `GOOGLE_API_KEY` in `.env`, run `python scripts/preflight.py`; it now exits non-zero if a required local prerequisite is missing. Start the app with ` .\scripts\start_windows.ps1 ` (or run the Uvicorn command below) and open the authenticated `GET /api/readiness` endpoint to see missing local configuration. A passing result cannot verify external billing, API quota, model access, OAuth scopes or publishing permissions.

The Windows setup script creates the virtual environment, installs dependencies, copies `.env.example`, and generates a strong random `APP_TOKEN` if the placeholder is present. The offline smoke test checks SQLite quota reservation, duplicate-submit protection, UI poller wiring and Stitch source preservation without contacting providers. Edit `.env` to add provider credentials. At minimum, set a long random `APP_TOKEN`. Leave `PUBLIC_APP_URL` blank for local use; set it to the browser-visible public URL only if you expose this app through a domain or tunnel. `UPLOAD_POST_PROFILE` must be a unique Upload-Post profile username using letters, numbers, `_`, `@` or `-` (do not use an email address with periods). For AI scripts, AI frame analysis/editing, video and photo generation configure `GOOGLE_API_KEY`. Uploaded-footage editing samples up to 18 frames and asks Gemini vision to select valid source time ranges before FFmpeg cuts and joins them. For generated UGC, the script includes a conversational voiceover; optional Edge TTS synthesizes it when `UGC_VOICEOVER_ENABLED=true` (requires internet access, and failure leaves the generated video intact). For Hailuo video rendering, also configure `FAL_KEY`. For trend-driven Autopilot and the trend research screen, configure `FIRECRAWL_API_KEY`. For social account connection, publishing and provider analytics, configure both `UPLOAD_POST_API_KEY` and `UPLOAD_POST_PROFILE`. Restart the server after editing `.env`; credentials are loaded when the process starts.

Start the app from the project root with ` .\scripts\start_windows.ps1 ` (recommended), or directly with ` .\.venv\Scripts\python.exe -m uvicorn ugc_engine.api:app --host 127.0.0.1 --port 8080 --workers 1 `. Open `http://127.0.0.1:8080`. The browser asks for `APP_TOKEN` on the first protected API request and stores it in local browser storage. Keep the token private.

## Credential checklist

| Goal | Configure | Also required |
|---|---|---|
| Generate scripts and Veo videos | `GOOGLE_API_KEY` | `APP_TOKEN`, FFmpeg on PATH, writable storage |
| Generate Hailuo videos | `GOOGLE_API_KEY`, `FAL_KEY` | `APP_TOKEN`, FFmpeg on PATH |
| Generate reference photo sets | `GOOGLE_API_KEY` | `APP_TOKEN`, writable storage |
| Trend research and Autopilot | `GOOGLE_API_KEY`, `FIRECRAWL_API_KEY` | FFmpeg, valid `AUTOPILOT_TIMEZONE`, enough schedule slots |
| Connect and publish to social accounts | `UPLOAD_POST_API_KEY`, `UPLOAD_POST_PROFILE` | Authorize each platform in Settings; keep test mode on until tested |
| Completion email | `SMTP_HOST` and optional SMTP credentials | Creator notification email in Settings |

Keys are stored only in the server `.env` (or hosting environment variables), never in the browser. Restart the server after changing them. The in-app readiness check confirms local presence and prerequisites, not that a provider key has billing, quota, model access or social permissions.

## Safety defaults

- `DRY_RUN=true` by default.
- Settings `fallback_test_mode` defaults to `true`.
- Autopilot defaults to OFF and only creates video drafts.
- Direct `auto_post` is rejected by the video creation API.
- The publishing queue requires approval by default.
- Live publishing requires all of: `DRY_RUN=false`, Settings `fallback_test_mode=false`, `ENABLE_LIVE_PUBLISHING=true`, `UPLOAD_POST_API_KEY`, `UPLOAD_POST_PROFILE`, and a connected/authorized destination account. The application still requires queue approval before a post can be sent.
- The Upload-Post adapter now follows its current documented profile, Connect JWT, disconnect, video-upload, scheduled-date, upload-status, post-analytics and profile-analytics endpoints. The API field mapping is documentation-aligned, but no live request has been made with your account. Keep live publishing disabled until you have confirmed the API key, profile and platform account connections. The UI reads actual connected/reauth states from your Upload-Post profile; it does not assume that a channel is connected.

To authorize social accounts, use **Settings → Connect**. The backend creates a single-use, 48-hour Upload-Post connection URL; the hosted provider page handles the OAuth flow and redirects back to Settings. Connected account handles and reauthorization status are read from the configured Upload-Post profile. Manage opens Upload-Post User Management; Disconnect uses the provider's social-account disconnect endpoint. The app does not collect social passwords or OAuth tokens.

## What the screens do

### Create

- `Score idea only` calls `POST /api/plan` and updates the original Stitch script/score card with the real result.
- `Generate Video` calls `POST /api/jobs`, polls the job, updates the original script card and displays a playable result with download and queue actions. Gemini creates a creator-style UGC concept, hook, scene prompts, captions and a conversational voiceover script; Veo/Hailuo renders the visuals, and optional Edge TTS adds spoken narration.
- The provider selector only enables providers whose server credentials are configured. Script generation always requires `GOOGLE_API_KEY`; Hailuo additionally requires `FAL_KEY`.
- `Reference Photo Set` calls `/api/photosets`, polls the job, displays generated images and downloads the ZIP. It also exposes the Flow/Veo prompt.
- `AI Edit Existing Footage` accepts up to 12 MP4, MOV, WEBM or M4V clips (500 MB combined by default; each clip is capped at `MAX_UPLOAD_DURATION_SECONDS`). Gemini vision reviews up to 18 sampled frames from the normalized combined source and proposes an ordered, source-validated edit decision list. The engine preserves the AI-selected creative order, trims/joins the selected moments, adds a selected natural/bright/warm/cinematic colour grade, applies optional clip fades, and exports vertical 1080p/720p, square 1080p or landscape 1080p. The Create page exposes creator-style profiles, narrator voice, optional AI narration, speech subtitles, colour, transition and export settings. The Videos page exposes a JSON-editable clip timeline plus hook/CTA and export controls; saving a revision calls the edit-plan API and rerenders from the retained normalized source without repeating Gemini analysis. Original uploads are retained unless Settings `auto_delete_raw` is enabled; the normalized source is retained for revisions.

### AI UGC production and editing capability map

| Capability | Current implementation | Requirement / limitation |
|---|---|---|
| Product-to-script generation | Gemini brief parsing for product, audience, supplied benefits, proof, objections and CTA; avoids inventing claims | `GOOGLE_API_KEY`; product facts must be included in the brief (no automatic product-page scraping) |
| AI-generated video scenes | Veo or Hailuo scene generation with a shared visual-continuity prompt | `GOOGLE_API_KEY`; Hailuo also needs `FAL_KEY`; reference-image identity lock is not implemented |
| AI voiceover | Edge TTS narration with selectable supported voice, rate and pitch | Base requirements install `edge-tts`; internet connection required; no voice cloning |
| Multiple AI presenters | Friendly creator, expert demonstrator, lifestyle creator and hands-only prompt profiles | Prompt-based identity direction; exact same generated face across independent scenes is not guaranteed |
| Multiple uploaded clips | Up to 12 clips normalized and combined into one source timeline | `MAX_UPLOAD_MB` combined upload limit and `MAX_UPLOAD_DURATION_SECONDS` per clip |
| Speech transcription | Local faster-whisper with word timestamps | Optional: `pip install -r requirements-ai.txt`; CPU transcription can be slow |
| Timed subtitles | Word-timed Edge TTS VTT captions for generated narration; Whisper word timestamps grouped into readable subtitle cues for uploaded speech; FFmpeg burns styled subtitles | FFmpeg must include the `subtitles`/libass filter; subtitle styling is fixed rather than a full kinetic-caption animation editor |
| Background replacement | AI foreground segmentation composited over a user-uploaded background image | Optional: `pip install -r requirements-ai-visuals.txt`; CPU-intensive and not tested in this packaging environment |
| Lighting enhancement | Natural, bright, warm and cinematic FFmpeg colour treatments | Colour correction only; not generative relighting or relighting a subject independently |
| Smart reframing | Optional OpenCV face-aware crop with smoothing | Install visual extras and set `UGC_SMART_REFRAME=true`; face tracking only, not product/object tracking |
| Transitions and sound effects | Clean cuts or short fades between clips; original audio retained | AI sound-effect generation and music generation are not implemented |
| Editable timeline | Edit segment start/end/reason, opening hook, CTA, colour, transition and export preset; rerender without repeating AI analysis | Simple structured timeline editor, not a drag-and-drop waveform/NLE |
| Export presets | Vertical 1080p/720p, square 1080p and landscape 1080p, H.264/AAC at 30 fps | Standard presets; platform-specific safe-zone overlays and per-platform upload validation are not automated |

The `/api/config` response now reports which optional capabilities are actually installed and enabled. The upload button is enabled only when Google API configuration plus FFmpeg and ffprobe are present. Product tracking, generative sound effects, reference-image presenter locking, drag-and-drop timeline editing and automatic platform safe-zone validation remain out of scope rather than being represented as available.

Optional install commands (do not install the visual extras unless you need them; background segmentation can be heavy on older CPUs):

```powershell
pip install -r requirements-ai.txt
pip install -r requirements-ai-visuals.txt
```

Set `UGC_SMART_REFRAME=true` in `.env` to enable face-aware framing after installing the visual extras. Background replacement becomes available when `rembg` and OpenCV are installed and a background image is attached to an upload.

### Settings

Creator name, handle, notification email, niche, persona prompt, brand voice, viral score threshold, AI disclosure, manual approval, test fallback, daily cap and raw-file cleanup preference are persisted in SQLite. Secrets are not read back into the browser or saved through the Settings API; configure them in `.env`.

Optional email completion notices require `SMTP_HOST` and the creator notification email. Configure `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` and `SMTP_TLS` as needed. Facebook profile analytics also requires `UPLOAD_POST_FACEBOOK_PAGE_ID`; LinkedIn organization analytics can use `UPLOAD_POST_LINKEDIN_PAGE_URN`.

### Autopilot

Autopilot stores the selected provider, target platforms (chosen with the per-platform Autopilot switches in Settings), niche, daily target, score threshold and `HH:MM` schedule slots. Autopilot only creates private drafts, so social accounts do not need to be connected until you queue a draft for publishing. It uses `AUTOPILOT_TIMEZONE` (default `Africa/Nairobi`) and the configured Firecrawl + Google/video provider credentials. It reserves schedule slots in SQLite to avoid duplicate runs after restart. Low-scoring ideas are rejected before rendering. `Run now` starts one draft run immediately. Nothing is automatically published.

Use one Uvicorn worker for this SQLite scheduler (the Docker command enforces one worker). For Docker deployments, attach a durable host/platform volume to `/data`; the image declares `/data` as its persistent data mount and stores both SQLite and generated media there. Inject `.env` values through the platform environment settings; secrets are not baked into the image. On Windows, `tzdata` is installed through `requirements.txt` so `Africa/Nairobi` can be resolved.

### Videos and What's Working

- Job metadata, logs, plan, status and media paths persist in SQLite. Generated media files remain under `OUTPUT_DIR` (default `videos/`).
- On restart, durably queued jobs that have not started are resumed. Jobs already inside an AI/provider operation are marked `interrupted` because their remote operation cannot be safely duplicated; queue briefs are marked failed and can be retried.
- Video Library supports search, status filtering, preview, download and delete for completed jobs.
- Photo-set history and ZIP downloads are available.
- Publishing Queue supports draft approval/rejection, brief rendering, provider scheduling/processing, partial completion, failure/retry and provider-status-unknown resolution. It includes an optional preferred publish timestamp, create-video-from-brief and explicit manual publish action.
- After approval, `Schedule with provider` sends the preferred time to Upload-Post using its `scheduled_date` field; Upload-Post handles delivery and the UI can synchronize provider status. A network/5xx response with uncertain acceptance is marked `unknown`; check the provider dashboard and explicitly confirm whether it published before retrying. `Process due approved posts` is a manual batch action for approved queue items whose time has arrived. There is no separate local scheduled-publishing daemon.
- Analytics reports actual job/queue counts and script scores. It can refresh account-level profile metrics and per-post metrics from Upload-Post. Metrics are only displayed when the provider returns them. No sample views, likes or engagement figures are invented.
- The existing ADK `create_pipeline` and `learn_pipeline` are exposed through the AI Agent Workflows section. Content strategy creates pending/approved briefs according to the manual-approval setting; use `Create video from brief` to render them. Draft generation does not require connected social accounts.

## Backend API coverage

- Config/health: `GET /api/health`, `GET /api/config`, `GET /api/readiness`
- Script planning: `POST /api/plan`
- Video jobs: `POST /api/jobs`, `POST /api/jobs/upload`, `GET /api/jobs`, `GET /api/jobs/{id}`, `GET /api/jobs/{id}/video`, `POST /api/jobs/{id}/edit-plan`, `POST /api/jobs/{id}/rerender`, `DELETE /api/jobs/{id}`
- Photo sets: `POST /api/photosets`, `GET /api/photosets`, `GET /api/photosets/{id}`, `DELETE /api/photosets/{id}`, image and ZIP routes
- Settings/connections: `GET/PUT /api/settings`, `GET /api/connections`, `POST /api/connections/connect`, `DELETE /api/connections/{platform}`
- Autopilot: `GET/PUT /api/autopilot`, status, runs and run-now routes
- Library/analytics: `GET /api/history`, `GET /api/analytics`, `GET /api/analytics/provider`, `POST /api/analytics/refresh`
- Publishing queue: `GET/POST /api/queue`, `PUT/DELETE /api/queue/{id}`, manual publish, provider scheduling/status sync, `POST /api/queue/{id}/resolve-unknown`, `POST /api/queue/publish-due`, and create-video-from-brief routes
- Research/learning/agents: `GET /api/trends`, `GET/POST /api/learnings`, `POST /api/agent/run`

All API routes except `/api/health` require the `X-Token` header. Query-string token authentication is disabled to avoid leaking credentials into browser history, logs or referrer data.

## Important operational notes

- `DB_PATH` defaults to `ugc_engine.db`; `OUTPUT_DIR` defaults to `videos/`. In Docker these are set to `/data/ugc_engine.db` and `/data/videos`; mount `/data` to durable storage and back it up.
- Daily render and photo-set limits use `AUTOPILOT_TIMEZONE` (default `Africa/Nairobi`), matching Autopilot schedule slots.
- Veo/Fal/image calls may incur provider charges. Check the provider's current pricing before enabling generation.
- The AI viral score is a heuristic score, not a probability of going viral.
- Firecrawl trend research uses its current v2 Search API; requests consume Firecrawl credits.
- Upload-Post hosts the OAuth connection page. The Settings page generates a short-lived connect link and reads each account's connected/reauth state from the configured profile. Authorize the selected platform before enabling live publishing.
- This is a local single-process SQLite application, not a multi-worker production deployment. For production, use a managed database, durable object storage and a proper task queue; keep Upload-Post OAuth hosted or use its supported Connect API.

## Validation status

- Python compilation and `node --check static/app.js`: passed.
- `python scripts/smoke_test.py`: passed (atomic Nairobi-local video/photo quotas, legacy-job migration, duplicate-submit protection, queue idempotency, draft targeting without connected accounts, polling wiring and original Stitch exports).
- HTML parsing: all five active pages passed with no duplicate IDs.
- FastAPI route/auth/readiness/job/queue/streamed-upload tests: passed with a stubbed Google SDK; this verifies local application wiring, not live Google access.
- Startup recovery test: queued-but-not-started jobs resumed; already-running jobs were marked interrupted and their quota released.
- FFmpeg integration test: two source clips were normalized and merged, deliberately reordered timeline segments were cut in AI-requested order, colour grading/fades were applied, and a 720×1280 H.264/AAC export was verified with ffprobe.
- Subtitle integration test: a timed SRT was burned into a sample video using the FFmpeg subtitles filter.
- FastAPI integration test: capability reporting, multi-file upload validation, editable timeline persistence and rerender route wiring passed with a stubbed Google SDK and mocked background worker.
- Background segmentation, OpenCV face tracking, faster-whisper transcription, Edge TTS network synthesis and live Gemini/Veo/Hailuo calls were not exercised in this offline environment.
- Live Google/FAL generation, Firecrawl, Upload-Post OAuth/publishing, provider analytics and Windows execution still require your credentials and device. No real social posts were published during validation.

The Google SDK packages could not be installed in the offline packaging environment. Install `requirements.txt` on your machine before starting the real application.


## Final verification note (2026-11-27)

The packaging environment is Linux, not Windows, and has no outbound package-index access. The Windows PowerShell installer and launcher have been hardened to stop on pip/preflight failures, but they have **not** been executed on a Windows machine. Install `requirements.txt` on the target PC, install FFmpeg separately, add `GOOGLE_API_KEY` and use `scripts/start_windows.ps1` for the first real-device test. The offline test suite does not prove live Gemini/Veo/Hailuo, Firecrawl, Edge TTS, Upload-Post OAuth/publishing or optional Whisper/rembg/OpenCV operation.
