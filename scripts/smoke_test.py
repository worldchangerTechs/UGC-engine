"""Offline smoke tests for UGC Engine core persistence and UI wiring.

Run from the project root after installing requirements:
    python scripts/smoke_test.py
No provider API keys or live publishing calls are made.
"""
from __future__ import annotations
import hashlib
import os
import tempfile
import threading
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ugc_engine import store


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="ugc-engine-smoke-") as temp:
        store.DB_PATH = str(Path(temp) / "smoke.sqlite3")

        # A failed/rejected job releases its quota; a successful job consumes it.
        check(store.reserve_render("failed-job", 1, "Africa/Nairobi"), "first render reservation should pass")
        check(not store.reserve_render("over-limit", 1, "Africa/Nairobi"), "second reservation should be blocked")
        check(store.renders_today("Africa/Nairobi") == 1, "reserved render should count")
        store.finish_render("failed-job", False)
        check(store.renders_today("Africa/Nairobi") == 0, "failed render should release quota")
        check(store.reserve_render("success-job", 1, "Africa/Nairobi"), "released quota should be reusable")
        store.finish_render("success-job", True)
        check(not store.reserve_render("third-job", 1, "Africa/Nairobi"), "successful render should consume quota")

        # Legacy pre-reservation records can be migrated into a reservation without double-counting.
        store.log_render("legacy-video")
        check(store.reserve_render("legacy-video", 2, "Africa/Nairobi"), "legacy video job should be resumable")
        check(store.renders_today("Africa/Nairobi") == 2, "legacy reservation should count exactly once")

        # Concurrent reservations must not exceed the daily cap.
        store.finish_render("success-job", False)
        outcomes = []
        lock = threading.Lock()
        def reserve(index: int) -> None:
            result = store.reserve_render(f"parallel-{index}", 2, "Africa/Nairobi")
            with lock: outcomes.append(result)
        threads = [threading.Thread(target=reserve, args=(i,)) for i in range(12)]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        check(sum(outcomes) == 1, f"atomic reservation allowed {sum(outcomes)} concurrent slots")

        # Photo-set failures release their daily reservation as well.
        check(store.reserve_photoset("photo-failed", 1, "Africa/Nairobi"), "first photo reservation should pass")
        check(not store.reserve_photoset("photo-over", 1, "Africa/Nairobi"), "photo cap should block a second reservation")
        store.finish_photoset("photo-failed", False)
        check(store.sets_today("Africa/Nairobi") == 0, "failed photo set should release quota")
        check(store.reserve_photoset("photo-success", 1, "Africa/Nairobi"), "photo quota should be reusable after failure")
        store.finish_photoset("photo-success", True)
        check(store.sets_today("Africa/Nairobi") == 1, "successful photo set should consume quota")
        store.log_render("plegacy-photo")
        check(store.reserve_photoset("plegacy-photo", 2, "Africa/Nairobi"), "legacy photo job should be resumable")
        check(store.sets_today("Africa/Nairobi") == 2, "legacy photo reservation should count exactly once")

        # Queue submissions can only be claimed once.
        post_id = store.add_post("tiktok", "caption", status="approved")
        check(store.claim_post_for_submission(post_id), "first submit claim should succeed")
        check(not store.claim_post_for_submission(post_id), "duplicate submit claim should be blocked")

        # Duplicate queue actions return existing per-platform records.
        existing = store.existing_job_platform_posts("job-1")
        check(existing == {}, "new job should have no queue posts")
        store.add_post("instagram", "caption", status="pending", job_id="job-1")
        existing = store.existing_job_platform_posts("job-1")
        check("instagram" in existing, "existing job/platform queue record should be discoverable")

    # The Videos brief action must call the video poller with the correct signature.
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    check("pollJob(r.id,'video',job=>" in js, "create-video-from-brief poller is not wired to video jobs")
    check("pollJob(r.id,()=>load())" not in js, "obsolete incorrect poller call remains")
    check("toggle.disabled=!supported.includes(platform)" in js, "Create platform targeting is incorrectly gated on connected social accounts")
    check("if(pipeline==='create'&&!platforms.length)" not in js, "Agent draft workflow still requires a connected platform")
    check("No connected social accounts. Connect one in Settings first." not in js, "Video draft queue still requires a connected account")

    # Original Stitch exports must remain exact copies of their source code.html files.
    pairs = [
        ("create", "create-original.html"),
        ("settings", "settings-original.html"),
        ("autopilot", "autopilot-original.html"),
    ]
    for folder, original in pairs:
        a = (ROOT / "stitch-source" / folder / "code.html").read_bytes()
        b = (ROOT / "stitch-source" / original).read_bytes()
        check(hashlib.sha256(a).digest() == hashlib.sha256(b).digest(), f"Stitch source mismatch: {folder}")

    print("UGC Engine offline smoke tests: PASS")
    print("- SQLite timezone-aware quota reservation and release")
    print("- Concurrent quota reservation is atomic")
    print("- Photo-set quota reservation, release and legacy-job migration")
    print("- Publishing submission claim prevents duplicate sends")
    print("- Queue idempotency lookup works")
    print("- Video brief frontend polling and disconnected-platform draft targeting are correct")
    print("- Original Stitch exports are byte-for-byte preserved")
    print("No external API calls or live posts were made.")


if __name__ == "__main__":
    main()
