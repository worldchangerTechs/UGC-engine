from __future__ import annotations
import os, shutil, sys
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

def status(label: str, ok: bool, detail: str = ""):
    print(f"[{'OK' if ok else 'MISSING'}] {label}" + (f": {detail}" if detail else ""))

print("UGC Engine preflight\n--------------------")
py_ok = sys.version_info >= (3, 11)
status("Python 3.11+", py_ok, sys.version.split()[0])
token = os.getenv("APP_TOKEN", "")
status("APP_TOKEN", bool(token) and token != "change-me" and len(token) >= 32, "Use a unique secret of at least 32 characters")
status("Google AI key", bool(os.getenv("GOOGLE_API_KEY")), "Needed for scripts, Veo and photo generation")
status("FAL key", bool(os.getenv("FAL_KEY")), "Optional; needed for Hailuo provider")
status("Firecrawl key", bool(os.getenv("FIRECRAWL_API_KEY")), "Optional; needed for trend research")
status("Upload-Post API key", bool(os.getenv("UPLOAD_POST_API_KEY")), "Optional; needed for social account connection/publishing")
status("Upload-Post profile", bool(os.getenv("UPLOAD_POST_PROFILE")), "Needed when using Upload-Post")
ffmpeg = shutil.which("ffmpeg")
ffprobe = shutil.which("ffprobe")
status("FFmpeg", bool(ffmpeg), ffmpeg or "Install FFmpeg and add it to PATH for video assembly")
status("ffprobe", bool(ffprobe), ffprobe or "Install the complete FFmpeg package; ffprobe is required for AI footage editing")
timezone_name = os.getenv("AUTOPILOT_TIMEZONE", "Africa/Nairobi")
try:
    ZoneInfo(timezone_name)
    timezone_ok = True
except (ZoneInfoNotFoundError, ValueError):
    timezone_ok = False
status("Autopilot timezone", timezone_ok, timezone_name if timezone_ok else "Use a valid IANA timezone, e.g. Africa/Nairobi")
status("Live publishing disabled", os.getenv("DRY_RUN", "true").lower() == "true" or os.getenv("ENABLE_LIVE_PUBLISHING", "false").lower() != "true", "Keep disabled until provider credentials and platform connections are verified")
output_dir = Path(os.getenv("OUTPUT_DIR", "videos"))
try:
    output_dir.mkdir(parents=True, exist_ok=True)
    probe = output_dir / ".ugc-write-test"
    probe.write_text("ok", encoding="utf-8")
    probe.unlink(missing_ok=True)
    output_ok = True
except OSError as exc:
    output_ok = False
    output_detail = str(exc)
else:
    output_detail = str(output_dir.resolve())
status("Output directory writable", output_ok, output_detail)
print("\nPreflight does not verify provider credentials against live services. It only checks local configuration.")
print("For the authenticated in-app checklist, start the server and open GET /api/readiness.")

# Exit non-zero when the app cannot safely start or perform its core AI workflows.
blockers = {
    "Python 3.11+": py_ok,
    "APP_TOKEN": bool(token) and token != "change-me" and len(token) >= 32,
    "Google AI key": bool(os.getenv("GOOGLE_API_KEY")),
    "FFmpeg": bool(ffmpeg),
    "ffprobe": bool(ffprobe),
    "Autopilot timezone": timezone_ok,
    "Output directory writable": output_ok,
}
failed = [name for name, ok in blockers.items() if not ok]
if failed:
    print("\nBLOCKED: " + ", ".join(failed))
    raise SystemExit(1)
print("\nPreflight passed: local core-generation prerequisites are present.")
