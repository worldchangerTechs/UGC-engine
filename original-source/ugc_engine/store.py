"""SQLite memory: the post queue, performance metrics, and learnings."""
import json
import sqlite3
from datetime import datetime, timezone
from .config import DB_PATH

def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE IF NOT EXISTS posts(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        platform TEXT, caption TEXT, media_prompt TEXT, media_url TEXT,
        status TEXT DEFAULT 'pending',      -- pending|approved|published|failed|rejected
        scheduled_for TEXT, job_id TEXT, metrics TEXT, error TEXT,
        created_at TEXT);
    CREATE TABLE IF NOT EXISTS renders(day TEXT, job_id TEXT);
    CREATE TABLE IF NOT EXISTS learnings(
        id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT, created_at TEXT);
    """)
    return c

def now():
    return datetime.now(timezone.utc).isoformat()

def add_post(platform, caption, media_prompt, scheduled_for, status="pending"):
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO posts(platform,caption,media_prompt,scheduled_for,status,created_at)"
            " VALUES(?,?,?,?,?,?)",
            (platform, caption, media_prompt, scheduled_for, status, now()))
        return cur.lastrowid

def list_posts(status=None):
    with _conn() as c:
        q, a = "SELECT * FROM posts", ()
        if status:
            q, a = q + " WHERE status=?", (status,)
        return [dict(r) for r in c.execute(q + " ORDER BY id DESC", a)]

def set_status(post_id, status, **fields):
    sets = ", ".join([f"{k}=?" for k in fields] + ["status=?"])
    with _conn() as c:
        c.execute(f"UPDATE posts SET {sets} WHERE id=?", (*fields.values(), status, post_id))

def due_posts():
    with _conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM posts WHERE status='approved' AND scheduled_for<=?", (now(),))]

def published_posts(limit=30):
    with _conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM posts WHERE status='published' ORDER BY id DESC LIMIT ?", (limit,))]

def save_metrics(post_id, metrics: dict):
    with _conn() as c:
        c.execute("UPDATE posts SET metrics=? WHERE id=?", (json.dumps(metrics), post_id))

def add_learning(text):
    with _conn() as c:
        c.execute("INSERT INTO learnings(text,created_at) VALUES(?,?)", (text, now()))

def get_learnings(limit=10) -> str:
    with _conn() as c:
        rows = c.execute("SELECT text FROM learnings ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return "\n".join(f"- {r['text']}" for r in rows) or "No learnings yet. Explore varied formats."

def _today():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")

def renders_today() -> int:          # generated videos (photo-set ids start with "p")
    with _conn() as c:
        return c.execute("SELECT COUNT(*) FROM renders WHERE day=? AND job_id NOT LIKE 'p%'", (_today(),)).fetchone()[0]

def sets_today() -> int:             # generated photo sets
    with _conn() as c:
        return c.execute("SELECT COUNT(*) FROM renders WHERE day=? AND job_id LIKE 'p%'", (_today(),)).fetchone()[0]

def log_render(job_id):
    with _conn() as c:
        c.execute("INSERT INTO renders(day,job_id) VALUES(?,?)", (_today(), job_id))
