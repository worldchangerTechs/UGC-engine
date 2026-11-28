"""SQLite persistence for jobs, photo sets, publishing queue, settings and learnings."""
from __future__ import annotations
import json, sqlite3, os
from contextlib import contextmanager
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pathlib import Path
from .config import DB_PATH


def _conn():
    path = Path(DB_PATH)
    if str(path.parent) not in ('.', ''):
        path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(path), timeout=30)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA journal_mode=WAL')
    c.execute('PRAGMA foreign_keys=ON')
    c.executescript("""
    CREATE TABLE IF NOT EXISTS posts(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        platform TEXT NOT NULL, caption TEXT NOT NULL DEFAULT '', media_prompt TEXT DEFAULT '',
        media_url TEXT DEFAULT '', media_path TEXT DEFAULT '', post_type TEXT NOT NULL DEFAULT 'publish', provider_id_type TEXT DEFAULT '', status TEXT NOT NULL DEFAULT 'pending',
        scheduled_for TEXT, job_id TEXT, metrics TEXT, error TEXT, created_at TEXT NOT NULL,
        updated_at TEXT);
    CREATE TABLE IF NOT EXISTS renders(day TEXT NOT NULL, job_id TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS video_usage(day TEXT NOT NULL, job_id TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT 'reserved', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS photo_usage(day TEXT NOT NULL, job_id TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT 'reserved', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS learnings(id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS app_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS autopilot_config(id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS autopilot_runs(
        id INTEGER PRIMARY KEY AUTOINCREMENT, run_key TEXT UNIQUE NOT NULL, slot TEXT NOT NULL,
        job_id TEXT, idea TEXT, status TEXT NOT NULL DEFAULT 'reserved', score REAL, error TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, revisions INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS jobs(
        id TEXT PRIMARY KEY, kind TEXT NOT NULL DEFAULT 'video', status TEXT NOT NULL,
        data TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at DESC);
    CREATE INDEX IF NOT EXISTS idx_posts_status ON posts(status);
    """)
    # Migrate databases created by earlier versions without destroying user data.
    cols = {r['name'] for r in c.execute('PRAGMA table_info(posts)')}
    for name, decl in [('media_path', "TEXT DEFAULT ''"), ('publish_attempt', "INTEGER NOT NULL DEFAULT 0"), ('script', "TEXT DEFAULT ''"), ('post_type', "TEXT NOT NULL DEFAULT 'publish'"), ('provider_id_type', "TEXT DEFAULT ''"), ('updated_at', 'TEXT')]:
        if name not in cols:
            c.execute(f'ALTER TABLE posts ADD COLUMN {name} {decl}')
    run_cols = {r['name'] for r in c.execute('PRAGMA table_info(autopilot_runs)')}
    if 'revisions' not in run_cols:
        c.execute('ALTER TABLE autopilot_runs ADD COLUMN revisions INTEGER NOT NULL DEFAULT 0')
    return c


@contextmanager
def _db():
    conn=_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _json_safe(value):
    return json.dumps(value, ensure_ascii=False, default=str)


def save_job(job: dict, kind: str | None = None):
    data = dict(job)
    jid = str(data.get('id') or '')
    if not jid:
        raise ValueError('Job is missing an id')
    job_kind = kind or data.get('kind') or ('photos' if jid.startswith('p') else 'video')
    stamp = now()
    with _db() as c:
        c.execute("""INSERT INTO jobs(id,kind,status,data,created_at,updated_at)
          VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
          kind=excluded.kind,status=excluded.status,data=excluded.data,updated_at=excluded.updated_at""",
          (jid, job_kind, str(data.get('status', 'queued')), _json_safe(data), stamp, stamp))


def get_job(job_id: str):
    with _db() as c:
        row = c.execute('SELECT data FROM jobs WHERE id=?', (job_id,)).fetchone()
    return json.loads(row['data']) if row else None


def list_jobs(limit=100, kind=None):
    with _db() as c:
        if kind:
            rows = c.execute('SELECT data FROM jobs WHERE kind=? ORDER BY created_at DESC LIMIT ?', (kind, limit)).fetchall()
        else:
            rows = c.execute('SELECT data FROM jobs ORDER BY created_at DESC LIMIT ?', (limit,)).fetchall()
    return [json.loads(r['data']) for r in rows]


def delete_job(job_id: str):
    with _db() as c:
        c.execute('DELETE FROM jobs WHERE id=?', (job_id,))


def add_post(platform, caption, media_prompt='', scheduled_for=None, status='pending', job_id=None, media_path='', post_type='publish', provider_id_type='', script='', publish_attempt=0):
    with _db() as c:
        cur = c.execute("""INSERT INTO posts(platform,caption,script,media_prompt,scheduled_for,status,job_id,media_path,publish_attempt,post_type,provider_id_type,created_at,updated_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""", (platform, caption, script, media_prompt, scheduled_for, status, job_id, media_path, int(publish_attempt), post_type, provider_id_type, now(), now()))
        return cur.lastrowid


def list_posts(status=None, limit=100):
    with _db() as c:
        q, a = 'SELECT * FROM posts', []
        if status:
            q += ' WHERE status=?'; a.append(status)
        rows = c.execute(q + ' ORDER BY id DESC LIMIT ?', (*a, limit)).fetchall()
    out=[]
    for r in rows:
        d=dict(r)
        try: d['metrics']=json.loads(d['metrics']) if d.get('metrics') else None
        except Exception: d['metrics']=None
        out.append(d)
    return out


def get_post(post_id):
    with _db() as c:
        row=c.execute('SELECT * FROM posts WHERE id=?',(post_id,)).fetchone()
    if not row: return None
    item=dict(row)
    try: item['metrics']=json.loads(item['metrics']) if item.get('metrics') else None
    except Exception: item['metrics']=None
    return item


def delete_post(post_id):
    with _db() as c:
        c.execute('DELETE FROM posts WHERE id=?',(post_id,))


def existing_job_platform_posts(job_id):
    with _db() as c:
        rows = c.execute("SELECT platform,id,status FROM posts WHERE job_id=?", (str(job_id),)).fetchall()
    return {r["platform"]: {"id": r["id"], "status": r["status"]} for r in rows}


def posts_for_job(job_id):
    with _db() as c:
        rows=c.execute('SELECT * FROM posts WHERE job_id=? ORDER BY id DESC',(str(job_id),)).fetchall()
    out=[]
    for r in rows:
        d=dict(r)
        try: d['metrics']=json.loads(d['metrics']) if d.get('metrics') else None
        except Exception: d['metrics']=None
        out.append(d)
    return out


def posts_for_media_path(media_path):
    with _db() as c:
        rows=c.execute('SELECT * FROM posts WHERE media_path=? ORDER BY id DESC',(str(media_path),)).fetchall()
    return [dict(r) for r in rows]


def increment_publish_attempt(post_id):
    with _db() as c:
        c.execute("UPDATE posts SET publish_attempt=publish_attempt+1, updated_at=? WHERE id=?",(now(),post_id))
        row=c.execute("SELECT publish_attempt FROM posts WHERE id=?",(post_id,)).fetchone()
    if not row: raise KeyError(f"Queue item {post_id} not found")
    return int(row["publish_attempt"])




def claim_post_for_submission(post_id: int) -> bool:
    """Atomically claim an approved queue item so concurrent clicks cannot double-submit it."""
    with _db() as c:
        cur = c.execute("UPDATE posts SET status='submitting',updated_at=? WHERE id=? AND status='approved'", (now(), post_id))
        return cur.rowcount == 1


def set_status(post_id, status, **fields):
    allowed={'job_id','provider_id_type','error','scheduled_for','media_url','media_path','caption','metrics'}
    values={k: (_json_safe(v) if k=='metrics' and not isinstance(v,str) else v) for k,v in fields.items() if k in allowed}
    values['status']=status; values['updated_at']=now()
    sets=', '.join(f'{k}=?' for k in values)
    with _db() as c:
        c.execute(f'UPDATE posts SET {sets} WHERE id=?', (*values.values(), post_id))


def due_posts():
    with _db() as c:
        rows=c.execute("SELECT * FROM posts WHERE status='approved' AND scheduled_for<=? ORDER BY scheduled_for", (now(),)).fetchall()
    return [dict(r) for r in rows]


def published_posts(limit=30):
    return [p for p in list_posts(status='published', limit=limit)]


def save_metrics(post_id, metrics: dict):
    with _db() as c:
        c.execute('UPDATE posts SET metrics=?,updated_at=? WHERE id=?', (_json_safe(metrics), now(), post_id))


def add_learning(text):
    with _db() as c:
        c.execute('INSERT INTO learnings(text,created_at) VALUES(?,?)', (text, now()))


def list_learnings(limit=50):
    with _db() as c:
        return [dict(r) for r in c.execute('SELECT * FROM learnings ORDER BY id DESC LIMIT ?', (limit,))]


def get_learnings(limit=10) -> str:
    rows=list_learnings(limit)
    return '\n'.join(f"- {r['text']}" for r in rows) or 'No learnings yet. Explore varied formats.'


def _today(timezone_name: str | None = None):
    name = timezone_name or os.getenv("AUTOPILOT_TIMEZONE", "Africa/Nairobi")
    try:
        return datetime.now(ZoneInfo(name)).date().isoformat()
    except (ZoneInfoNotFoundError, ValueError):
        return datetime.now().astimezone().date().isoformat()


def renders_today(timezone_name: str | None = None):
    """Count successful and currently reserved video renders in the configured local day."""
    day = _today(timezone_name)
    with _db() as c:
        current = c.execute("SELECT COUNT(*) FROM video_usage WHERE day=? AND status IN ('reserved','success')", (day,)).fetchone()[0]
        legacy = c.execute("SELECT COUNT(*) FROM renders r WHERE r.day=? AND r.job_id NOT LIKE 'p%' AND NOT EXISTS (SELECT 1 FROM video_usage u WHERE u.job_id=r.job_id)", (day,)).fetchone()[0]
        return int(current) + int(legacy)


def reserve_render(job_id: str, limit: int, timezone_name: str | None = None) -> bool:
    """Atomically reserve one render slot; failed jobs release quota when finished."""
    day = _today(timezone_name)
    with _db() as c:
        c.execute("BEGIN IMMEDIATE")
        existing = c.execute("SELECT status FROM video_usage WHERE job_id=?", (job_id,)).fetchone()
        if existing:
            return existing['status'] in ('reserved', 'success')
        current = c.execute("SELECT COUNT(*) FROM video_usage WHERE day=? AND status IN ('reserved','success')", (day,)).fetchone()[0]
        legacy = c.execute("SELECT COUNT(*) FROM renders r WHERE r.day=? AND r.job_id NOT LIKE 'p%' AND r.job_id<>? AND NOT EXISTS (SELECT 1 FROM video_usage u WHERE u.job_id=r.job_id)", (day, job_id)).fetchone()[0]
        if int(current) + int(legacy) >= int(limit):
            return False
        stamp = now()
        c.execute("INSERT INTO video_usage(day,job_id,status,created_at,updated_at) VALUES(?,?,'reserved',?,?)", (day, job_id, stamp, stamp))
        return True


def finish_render(job_id: str, success: bool) -> None:
    with _db() as c:
        c.execute("UPDATE video_usage SET status=?,updated_at=? WHERE job_id=?", ('success' if success else 'failed', now(), job_id))

def sets_today(timezone_name: str | None = None):
    day = _today(timezone_name)
    with _db() as c:
        current = c.execute("SELECT COUNT(*) FROM photo_usage WHERE day=? AND status IN ('reserved','success')", (day,)).fetchone()[0]
        legacy = c.execute("SELECT COUNT(*) FROM renders r WHERE r.day=? AND r.job_id LIKE 'p%' AND NOT EXISTS (SELECT 1 FROM photo_usage u WHERE u.job_id=r.job_id)", (day,)).fetchone()[0]
        return int(current) + int(legacy)


def reserve_photoset(job_id: str, limit: int, timezone_name: str | None = None) -> bool:
    day = _today(timezone_name)
    with _db() as c:
        c.execute("BEGIN IMMEDIATE")
        existing = c.execute("SELECT status FROM photo_usage WHERE job_id=?", (job_id,)).fetchone()
        if existing: return existing['status'] in ('reserved', 'success')
        current = c.execute("SELECT COUNT(*) FROM photo_usage WHERE day=? AND status IN ('reserved','success')", (day,)).fetchone()[0]
        legacy = c.execute("SELECT COUNT(*) FROM renders r WHERE r.day=? AND r.job_id LIKE 'p%' AND r.job_id<>? AND NOT EXISTS (SELECT 1 FROM photo_usage u WHERE u.job_id=r.job_id)", (day, job_id)).fetchone()[0]
        if int(current) + int(legacy) >= int(limit): return False
        stamp = now()
        c.execute("INSERT INTO photo_usage(day,job_id,status,created_at,updated_at) VALUES(?,?,'reserved',?,?)", (day, job_id, stamp, stamp))
        return True


def finish_photoset(job_id: str, success: bool) -> None:
    with _db() as c:
        c.execute("UPDATE photo_usage SET status=?,updated_at=? WHERE job_id=?", ('success' if success else 'failed', now(), job_id))


def log_render(job_id):
    # Legacy compatibility for pre-reservation photo jobs; new jobs use reserve_photoset.
    with _db() as c:
        exists=c.execute('SELECT 1 FROM renders WHERE job_id=?', (job_id,)).fetchone()
        if not exists: c.execute('INSERT INTO renders(day,job_id) VALUES(?,?)', (_today(), job_id))


def get_json_setting(key: str, default: dict) -> dict:
    with _db() as c:
        row=c.execute('SELECT value FROM app_settings WHERE key=?', (key,)).fetchone()
    return json.loads(row['value']) if row else dict(default)


def save_json_setting(key: str, value: dict):
    with _db() as c:
        c.execute('INSERT INTO app_settings(key,value,updated_at) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at',
                  (key, _json_safe(value), now()))


def get_autopilot(default: dict):
    with _db() as c:
        row=c.execute('SELECT value FROM autopilot_config WHERE id=1').fetchone()
    return json.loads(row['value']) if row else dict(default)


def save_autopilot(value: dict):
    with _db() as c:
        c.execute('INSERT INTO autopilot_config(id,value,updated_at) VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at', (_json_safe(value), now()))


def create_autopilot_run(run_key: str, slot: str):
    with _db() as c:
        cur=c.execute("INSERT OR IGNORE INTO autopilot_runs(run_key,slot,status,created_at,updated_at) VALUES(?,?,'reserved',?,?)", (run_key,slot,now(),now()))
        return cur.lastrowid if cur.rowcount else None


def autopilot_run_exists(run_key: str):
    with _db() as c:
        return c.execute('SELECT 1 FROM autopilot_runs WHERE run_key=?', (run_key,)).fetchone() is not None


def update_autopilot_run(run_id: int, **fields):
    allowed={'job_id','idea','status','score','error','revisions'}
    values={k:v for k,v in fields.items() if k in allowed}
    if not values:return
    values['updated_at']=now(); sets=','.join(f'{k}=?' for k in values)
    with _db() as c: c.execute(f'UPDATE autopilot_runs SET {sets} WHERE id=?', (*values.values(),run_id))


def autopilot_runs_today(day: str):
    with _db() as c: return c.execute('SELECT COUNT(*) FROM autopilot_runs WHERE run_key LIKE ?', (day+':%',)).fetchone()[0]


def autopilot_successful_runs_today(day: str):
    with _db() as c: return c.execute("SELECT COUNT(*) FROM autopilot_runs WHERE run_key LIKE ? AND status IN ('ready','posted','running','queued','reserved')", (day+':%',)).fetchone()[0]


def list_autopilot_runs(limit=20):
    with _db() as c: return [dict(r) for r in c.execute('SELECT * FROM autopilot_runs ORDER BY id DESC LIMIT ?', (limit,))]


def interrupt_active_autopilot_runs(keep_run_ids=None):
    """Mark non-resumable active runs interrupted after restart; preserve runs attached to queued jobs."""
    keep = sorted({int(x) for x in (keep_run_ids or []) if x is not None})
    with _db() as c:
        if keep:
            placeholders = ",".join("?" for _ in keep)
            c.execute(f"UPDATE autopilot_runs SET status='interrupted', error='Server restarted while this Autopilot run was active.', updated_at=? WHERE status IN ('reserved','running','queued') AND id NOT IN ({placeholders})", (now(), *keep))
        else:
            c.execute("UPDATE autopilot_runs SET status='interrupted', error='Server restarted while this Autopilot run was active.', updated_at=? WHERE status IN ('reserved','running','queued')", (now(),))
