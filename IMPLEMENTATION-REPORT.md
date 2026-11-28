# UGC Engine — Frontend / Backend Integration Report

## Design preservation

The three original Stitch exports were retained byte-for-byte:

- Create: `stitch-source/create-original.html`
- Settings: `stitch-source/settings-original.html`
- Autopilot: `stitch-source/autopilot-original.html`

Their complete original ZIP contents (`code.html`, `screen.png`, `DESIGN.md`) are also retained under `stitch-source/create/`, `stitch-source/settings/` and `stitch-source/autopilot/`. The original UGC Engine ZIP is preserved under `original-source/` for rollback/reference.

The active Create, Settings and Autopilot pages use the supplied Stitch markup/design language. Videos and What's Working are added pages using the same design tokens, typography, sidebar and card treatment because the supplied Stitch ZIPs did not include dedicated pages for those destinations.

## Frontend files

| File | Role |
|---|---|
| `static/index.html` | Integrated Create screen; script score, provider selection, platform-target selection independent of social-account connection, video generation, uploaded-video normalization/caption workflow and photo-set workflow |
| `static/settings.html` | Integrated Settings screen; creator persona, safety settings, real social connection states, per-platform Autopilot selection and server-provider diagnostics |
| `static/autopilot.html` | Integrated Autopilot screen; enable/pause, provider, niche, daily target, quality threshold, local-time schedule, selected platforms, run-now and run history |
| `static/videos.html` | New Stitch-style extension; persistent video/photo library, publishing queue, approval, preferred time, provider scheduling, status sync and retry handling |
| `static/analytics.html` | New Stitch-style extension; actual job/queue metrics, provider profile/post analytics, trend research, learnings and agent workflows |
| `static/app.js` | Shared authenticated API client, forms, validation, polling, UI state, media previews/downloads, queue actions, social connections and status rendering |

## Backend files

| File | Work completed |
|---|---|
| `ugc_engine/api.py` | Authenticated API surface for all frontend workflows; provider/FFmpeg/storage diagnostics; safe video/photo routes; Settings; Autopilot; hosted social connections; persistent library; queue approval/scheduling/status; analytics; trends; learnings and ADK workflow execution |
| `ugc_engine/store.py` | SQLite persistence and migrations for jobs, settings, Autopilot runs, publishing queue, spoken scripts, provider IDs and metrics; startup recovery helpers |
| `ugc_engine/studio.py` | Quality threshold enforcement, creator persona, persistent job state, upload analysis, optional SMTP notices, raw temporary cleanup, queue hand-off and disabled legacy direct auto-post |
| `ugc_engine/autopilot.py` | Timezone-aware draft scheduler, atomic daily render reservations, slot de-duplication, manual run-now, restart recovery and run history |
| `ugc_engine/photos.py` | Existing reference-photo workflow is connected to the frontend; creator persona is passed into refinement |
| `ugc_engine/agents.py` | Agent brief workflow now asks for and retains the spoken script as well as caption and visual prompt |
| `ugc_engine/tools/agent_tools.py` | Platform validation, approval-aware queue drafts, script storage, performance metrics and learning persistence |
| `ugc_engine/tools/publisher.py` | Single Upload-Post adapter for hosted Connect JWT links, profile/account status, disconnect, idempotent upload, scheduled posts, provider status, post analytics and profile analytics |
| `ugc_engine/tools/trends.py` | Firecrawl v2 Search request/response normalization |
| `ugc_engine/cli.py` | Existing CLI workflows remain available; UI equivalents exist for create/learn, queue, approval and publish-due actions |
| `ugc_engine/config.py` | Existing configuration source retained |

## Backend-to-frontend coverage

- Video planning/scoring: Create page.
- Video rendering: Create page and Create video from brief in Videos.
- AI uploaded-footage editing: Create page; Gemini vision samples frames and proposes cut ranges, FFmpeg trims/joins/reframes the selected moments, and AI hook/CTA overlays plus platform caption drafts are added. Source audio is retained and the original is kept unless raw-file deletion is enabled.
- Photo-set generation, image preview and ZIP download: Create page and Videos library.
- Trend research: What's Working.
- Agent content creation and learning: What's Working; resulting briefs are visible in the publishing queue with spoken script and visual direction.
- Draft approval/rejection: Videos queue.
- Manual publish: Videos queue, behind server safety gates.
- Provider scheduling and status synchronization: Videos queue, behind server safety gates.
- Social account linking/status/disconnect: Settings via Upload-Post hosted Connect flow.
- Creator persona, brand voice, niche, thresholds, daily caps and safety: Settings.
- Autopilot schedule, draft target platforms, provider, daily target, score threshold and run history: Autopilot + Settings platform toggles.
- Persistent video/photo history: Videos.
- Actual provider analytics and local generation/queue outcomes: What's Working.

## Important safety behavior

- `DRY_RUN=true` by default.
- Creator `fallback_test_mode=true` by default.
- Autopilot is OFF by default and only generates drafts.
- Direct `auto_post=true` is rejected; the legacy `studio.post()` path is deliberately disabled.
- Publishing requires explicit approval, configured Upload-Post credentials/profile, `DRY_RUN=false`, `fallback_test_mode=false` and `ENABLE_LIVE_PUBLISHING=true`.
- Autopilot draft creation does not require connected social accounts. A target platform must be connected and authorized before the publisher submits a post.
- The provider request uses per-attempt idempotency keys. A known provider rejection can be retried as a new attempt; a network/5xx outcome is marked `unknown` and the UI requires the user to check Upload-Post before confirming whether it was published or safe to retry.
- Provider metrics are displayed only when returned by Upload-Post; the app does not invent views, likes or engagement.
- AI disclosure text and the provider AI-generated flag are applied when the disclosure setting is enabled.

## Remaining external prerequisites / limitations

1. Set `GOOGLE_API_KEY` for script scoring, Veo and photo generation. Set `FAL_KEY` if using Hailuo.
2. Install the complete FFmpeg package (both `ffmpeg` and `ffprobe`) and make sure they are on the server PATH. `ffprobe` is required for AI footage editing.
3. Set `FIRECRAWL_API_KEY` for trend research and trend-based Autopilot.
4. Set `UPLOAD_POST_API_KEY` and `UPLOAD_POST_PROFILE`. Use Settings → Connect to authorize each social network through Upload-Post's hosted flow. Set `PUBLIC_APP_URL` if the app is accessed through a public domain/tunnel.
5. Facebook profile analytics requires `UPLOAD_POST_FACEBOOK_PAGE_ID`; LinkedIn organization analytics may require `UPLOAD_POST_LINKEDIN_PAGE_URN`.
6. SMTP completion emails require the optional SMTP environment variables.
7. Upload-Post API mapping follows its current documented endpoints, but no live account upload/schedule/analytics request was made in this build environment. Test with one approved draft before enabling live publishing.
8. Autopilot creates drafts only. Provider scheduling is an explicit action after approval; there is no local automatic publishing daemon.
9. AI footage editing is frame-sampled (up to 18 still frames), not continuous-motion understanding. It selects and joins time ranges, reframes to 1080×1920, adds a short hook/CTA overlay and drafts platform captions. It does not yet perform object tracking, background replacement, relighting, speech transcription or animated subtitles. The original is retained unless `auto_delete_raw` is enabled.
10. The application uses local SQLite and a single-process scheduler. Use one Uvicorn worker. For production, move to a managed database, durable media storage and a dedicated task queue.

## Validation performed before the final hardening pass

- Python compilation and JavaScript syntax checks passed.
- HTML parsing passed for all five active pages; no duplicate IDs or unclosed tags were found.
- Original Stitch `code.html` files were compared with preserved source copies and are byte-for-byte identical.
- Real FFmpeg normalization was exercised with a generated test clip.
- Live Google/FAL generation, ADK agent execution, Firecrawl, social OAuth, Upload-Post publishing and provider analytics were not run because they require external credentials and account authorization.

## Follow-up mismatch fixes (2026-11-27)

- Removed query-string token authentication; the frontend uses the `X-Token` header.
- Removed the social-account prerequisite from Autopilot and AI-agent draft generation; social authorization is checked only when publishing.
- Unified daily render/photo-set limits with the configured local timezone (default Africa/Nairobi), using atomic reservations so failed jobs release quota.
- Added persisted Autopilot revision counts and corrected daily-target accounting for failed versus active/successful runs.
- Added FFmpeg vertical normalization for uploaded videos, streamed upload handling, configurable upload-size limits and optional raw-source deletion after successful processing.
- Added Docker `/data` volume configuration for database/media persistence and pinned the container to one Uvicorn worker.


## Final hardening and validation pass

- Fixed the Videos queue's create-video-from-brief polling call to use the video job type and refresh the queue after completion.
- Added atomic SQLite daily render and photo-set reservations in `AUTOPILOT_TIMEZONE`; successful and active jobs count against the cap, while failed, rejected and interrupted jobs release their reservation.
- Added idempotent per-job/platform queue creation and atomic `approved` → `submitting` claims to reduce duplicate publishing caused by repeated clicks or concurrent requests.
- Added bounded Gemini transient retries, plan-response validation and a configurable Veo operation timeout.
- Added `/api/readiness` and surfaced its local readiness state in Settings. It does not test live provider credentials or billing.
- Added safe startup recovery: queued jobs are resumed; already-running AI/provider operations are marked interrupted and their quota reservation is released.
- Added an offline smoke-test script at `scripts/smoke_test.py`.

Validation run in this pass: Python compilation passed; JavaScript syntax passed; offline SQLite concurrency/quota/queue tests passed; FastAPI route registration, token-header authentication, query-token rejection, readiness, mocked video-job/queue idempotency and streamed-upload tests passed using a stubbed Google SDK; startup queued-job recovery passed; FFmpeg normalization and optional source deletion passed using a generated test clip; original Stitch source exports remain byte-for-byte identical. No real Google, Firecrawl, FAL or Upload-Post calls were made, and no live social posts were published.


## AI UGC generation and footage editing upgrade (2026-11-27)

- Generated UGC plans now request a natural creator-style voiceover, hook and CTA alongside scene prompts and platform captions. The default scene count is three (roughly 24 seconds); increase `MAX_SCENES` only when provider cost/quotas allow.
- Optional Edge TTS narration (`UGC_VOICEOVER_ENABLED=true`, `UGC_VOICE=en-US-JennyNeural`) synthesizes the generated narration and mixes it with scene audio. It requires internet access; synthesis failures are logged without discarding the generated video.
- Uploaded footage now uses Gemini vision to inspect up to 18 timestamped frames and return source-bounded edit segments. FFmpeg cuts and joins the selected moments, converts the result to vertical 1080×1920/30 fps, retains source audio, and burns the AI hook/CTA into the opening/closing moments.
- Platform captions are drafted from the creator brief and AI visual summary. If caption drafting fails after a successful edit, the video remains ready and the log records the caption failure.
- Uploads reserve the same local-day video quota as generated videos. `ffprobe` is checked in readiness/preflight and is required for footage editing.
- Validation: synthetic footage was frame-sampled with a mocked Gemini response; the resulting two-segment edit rendered successfully with 1080×1920 output, retained audio and hook/CTA overlays. This validates the analysis contract and FFmpeg stage, not live Gemini decisions or real user footage.


## AI editing and UGC capability expansion (2026-11-27)

Implemented in this revision:
- Fixed `/api/config.capabilities.footage_ai_editing`; the Create page upload control now enables only when Google API key, FFmpeg and ffprobe are present.
- Improved product-specific script planning and added presenter prompt profiles (friendly creator, expert demonstrator, lifestyle creator, hands-only) with shared visual-continuity guidance across generated scenes.
- Added selectable Edge TTS voice, rate and pitch for generated narration and uploaded-footage narration.
- Added multi-file upload (up to 12 clips, 500 MB combined by default), media stream validation, per-clip duration ceiling, normalization and a combined source timeline.
- Preserved the AI director's chosen creative segment order instead of sorting cuts chronologically.
- Added colour grades, cut/fade transitions, and vertical 1080p/720p, square 1080p and landscape 1080p exports.
- Added optional faster-whisper word-timed transcription for uploaded speech and timed subtitle rendering; Edge TTS VTT subtitles can be burned for generated narration.
- Added optional rembg + OpenCV background replacement using an uploaded image, and optional OpenCV face-aware crop controlled by `UGC_SMART_REFRAME=true`.
- Added a Videos-page timeline revision workflow with editable segment JSON, hook, CTA, colour, transition and export controls; `POST /api/jobs/{id}/edit-plan` validates ranges and `POST /api/jobs/{id}/rerender` rerenders without re-running Gemini analysis.
- Added capability flags for optional dependencies and explicit flags for unsupported product tracking and AI sound-effect generation.

Known limitations retained deliberately:
- Presenter profiles are prompt-based; exact face/identity consistency across separately generated scenes requires a reference-image/video workflow and is not guaranteed here.
- Smart reframing tracks faces only, not products or arbitrary objects.
- Colour grading is deterministic FFmpeg correction, not AI relighting.
- Transitions are cuts or short fades; generated sound effects/music are not implemented.
- Timeline editing is structured JSON plus controls, not a full drag-and-drop waveform editor.
- Background replacement, face-aware framing, Whisper and Edge TTS network output depend on optional dependencies/device resources and were not all tested in this offline environment.

## Final release audit (2026-11-27)

- Frontend API route audit passed: all 33 API route patterns used by the shared frontend resolve to one of the 47 FastAPI route handlers.
- API auth audit passed: every `/api/*` route except `/api/health` requires the `X-Token` dependency. Authenticated configuration/read endpoints, settings persistence, Autopilot persistence, learnings and invalid-upload validation were exercised through FastAPI TestClient with Google SDK imports stubbed; no real provider request was made.
- UI control review found prototype/demo actions that had no backend record or operation. Test/Live mode switches are now visibly server-controlled and disabled; hidden demo-card render/review/log actions are disabled; the live Autopilot queue refresh and Settings shortcut are wired to real actions. Avatar, cache purge and secret editing remain disabled with explanations.
- Added a frontend route/HTML/auth audit script, a four-preset media matrix test, a Windows startup launcher and non-zero preflight failures for missing required settings.
- Four FFmpeg export formats passed with expected dimensions, H.264/AAC streams and retained source audio. The Edge TTS mixing/subtitle code path passed using a local synthetic-audio stub. This does not validate the real Edge TTS service or generated voice quality.
- Core SQLite smoke test, AI edit pipeline smoke test, media matrix, JS syntax, Python compilation, HTML parsing and ZIP integrity passed.
- Windows PowerShell scripts were reviewed and hardened but could not be executed in this Linux environment. The Google/FAL/Firecrawl/Upload-Post SDK/provider integrations and live OAuth/publishing still require installation, valid credentials and user authorization on the target PC.
