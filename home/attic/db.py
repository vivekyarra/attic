import json
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS items(
    id TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL,
    state TEXT NOT NULL, family TEXT NOT NULL, format TEXT NOT NULL,
    sample_id TEXT, file_id TEXT, size INTEGER,
    result TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    parent_id TEXT, sha256 TEXT, magic_hex TEXT, mime TEXT, local_path TEXT,
    priority INTEGER NOT NULL DEFAULT 3, attempts INTEGER NOT NULL DEFAULT 0,
    not_before REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS events(
    id INTEGER PRIMARY KEY, item_id TEXT NOT NULL, state TEXT NOT NULL,
    message TEXT NOT NULL, ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_item ON events(item_id, id);
CREATE INDEX IF NOT EXISTS jobs_state ON items(state, priority, created_at);
CREATE TABLE IF NOT EXISTS requests(visitor TEXT NOT NULL, ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS requests_ts ON requests(ts);
CREATE TABLE IF NOT EXISTS shelves(
    sprite_name TEXT NOT NULL, family TEXT NOT NULL, mode TEXT NOT NULL,
    checkpoint_id TEXT, comment TEXT, tools_json TEXT NOT NULL DEFAULT '{}',
    recipe_sha256 TEXT, files_rescued INTEGER NOT NULL DEFAULT 0,
    last_woken TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    PRIMARY KEY (sprite_name, family)
);
CREATE TABLE IF NOT EXISTS methods(
    id INTEGER PRIMARY KEY, family TEXT NOT NULL, name TEXT NOT NULL, tool TEXT,
    origin TEXT NOT NULL, promoted_by TEXT, magic_hex TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lab_runs(
    id TEXT PRIMARY KEY, item_ids_json TEXT NOT NULL, magic_hex TEXT NOT NULL,
    status TEXT NOT NULL, transcript TEXT NOT NULL DEFAULT '', decoder TEXT,
    test_result_json TEXT, jev_json TEXT, human_decision TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dossiers(key TEXT PRIMARY KEY, summary TEXT NOT NULL, sources_json TEXT NOT NULL, created_at TEXT NOT NULL);
"""


class Ledger:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.executescript(SCHEMA)
            columns = {r["name"] for r in db.execute("PRAGMA table_info(items)")}
            if "box_root" not in columns:  # migration for ledgers created before Box delivery
                db.execute("ALTER TABLE items ADD COLUMN box_root TEXT")
            try:
                db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(item_id UNINDEXED, source UNINDEXED, name, body)")
                self.fts = True
            except sqlite3.OperationalError:
                db.execute("CREATE TABLE IF NOT EXISTS search(item_id TEXT, source TEXT, name TEXT, body TEXT)")
                self.fts = False

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    # ---- rate limiting -------------------------------------------------
    def rate_check(self, visitor, now, per_minute, per_hour):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM requests WHERE ts <= ?", (now - 3600,))
            active = db.execute("SELECT COUNT(*) FROM requests").fetchone()[0]
            recent = db.execute("SELECT COUNT(*) FROM requests WHERE visitor=? AND ts>?", (visitor, now - 60)).fetchone()[0]
            if active >= per_hour or recent >= per_minute:
                return False
            db.execute("INSERT INTO requests VALUES (?,?)", (visitor, now))
            return True

    # ---- items and the job queue ----------------------------------------
    def enqueue(self, item_id, name, source, family, format_name, *, sample_id=None, file_id=None, size=None,
                parent_id=None, local_path=None, priority=3, box_root=None):
        now = stamp()
        with self.connect() as db:
            db.execute("""
                INSERT INTO items (id, name, source, state, family, format, sample_id, file_id, size,
                                   created_at, updated_at, parent_id, local_path, priority, box_root)
                VALUES (?, ?, ?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (item_id, name, source, family, format_name, sample_id, file_id, size, now, now, parent_id, local_path, priority, box_root))
            origin = "Extracted from its parent archive" if parent_id else "Original registered"
            for state, message in (("found", origin), ("queued", "Waiting for an available workbench")):
                db.execute("INSERT INTO events(item_id,state,message,ts) VALUES (?,?,?,?)", (item_id, state, message, now))

    def recover(self):
        with self.connect() as db:
            for row in db.execute("SELECT id FROM items WHERE state IN ('identified','rescuing')").fetchall():
                self._record(db, row["id"], "queued", "Interrupted rescue returned to queue")

    def claim(self, now=None):
        now = time.time() if now is None else now
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT * FROM items WHERE state='queued' AND not_before<=?
                                ORDER BY priority DESC, created_at, rowid LIMIT 1""", (now,)).fetchone()
            if row:
                db.execute("UPDATE items SET attempts=attempts+1 WHERE id=?", (row["id"],))
                self._record(db, row["id"], "rescuing", "Workbench claimed the rescue")
            return dict(row) if row else None

    def defer(self, item_id, seconds, message):
        with self.connect() as db:
            db.execute("UPDATE items SET not_before=? WHERE id=?", (time.time() + seconds, item_id))
            self._record(db, item_id, "queued", message)

    def requeue(self, item_id, message):
        with self.connect() as db:
            db.execute("UPDATE items SET attempts=0, not_before=0 WHERE id=?", (item_id,))
            self._record(db, item_id, "queued", message)

    def _record(self, db, item_id, state, message):
        now = stamp()
        db.execute("UPDATE items SET state=?, updated_at=? WHERE id=?", (state, now, item_id))
        db.execute("INSERT INTO events(item_id,state,message,ts) VALUES (?,?,?,?)", (item_id, state, message, now))

    def progress(self, item_id, state, message):
        with self.connect() as db:
            self._record(db, item_id, state, message)

    def note(self, item_id, message):
        """Add a timeline line without changing state."""
        with self.connect() as db:
            state = db.execute("SELECT state FROM items WHERE id=?", (item_id,)).fetchone()["state"]
            db.execute("INSERT INTO events(item_id,state,message,ts) VALUES (?,?,?,?)", (item_id, state, message, stamp()))

    def annotate(self, item_id, **fields):
        allowed = {"sha256", "magic_hex", "mime", "family", "format", "priority", "size"}
        fields = {k: v for k, v in fields.items() if k in allowed}
        if not fields:
            return
        with self.connect() as db:
            db.execute(f"UPDATE items SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?", (*fields.values(), item_id))

    def finish(self, item_id, result):
        with self.connect() as db:
            db.execute("UPDATE items SET result=?, family=?, format=? WHERE id=?",
                       (json.dumps(result), result["family"], result["format"], item_id))
            self._record(db, item_id, result["outcome"], result["explanation"])

    def update_result(self, item_id, result):
        with self.connect() as db:
            db.execute("UPDATE items SET result=? WHERE id=?", (json.dumps(result), item_id))

    def get(self, item_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
            return dict(row) if row else None

    def list(self, scope, state=None, family=None, query=None, limit=200):
        with self.connect() as db:
            rows = db.execute(
                """SELECT * FROM items WHERE source=? AND (? IS NULL OR state=?) AND (? IS NULL OR family=?)
                   AND (? IS NULL OR name LIKE ?) ORDER BY created_at DESC, rowid DESC LIMIT ?""",
                (scope, state, state, family, family, query, f"%{query}%" if query else None, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def all_items(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM items ORDER BY created_at").fetchall()]

    def counts(self):
        with self.connect() as db:
            return {r["state"]: r["n"] for r in db.execute("SELECT state, COUNT(*) n FROM items GROUP BY state")}

    def events(self, item_id, after=0):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM events WHERE item_id=? AND id>? ORDER BY id LIMIT 300", (item_id, after)).fetchall()
            return [dict(row) for row in rows]

    # ---- search ---------------------------------------------------------
    def index(self, item_id, source, name, body):
        with self.connect() as db:
            db.execute("DELETE FROM search WHERE item_id=?", (item_id,))
            db.execute("INSERT INTO search(item_id, source, name, body) VALUES (?,?,?,?)", (item_id, source, name, body[:200_000]))

    def search(self, sources, query, limit=20):
        marks = ",".join("?" * len(sources))
        with self.connect() as db:
            if self.fts:
                terms = " OR ".join('"' + t.replace('"', "") + '"' for t in query.split() if t.strip())
                if not terms:
                    return []
                try:
                    rows = db.execute(
                        f"""SELECT item_id, snippet(search, 3, '', '', ' … ', 18) AS snippet, bm25(search) AS score
                            FROM search WHERE search MATCH ? AND source IN ({marks}) ORDER BY score LIMIT ?""",
                        (terms, *sources, limit)).fetchall()
                except sqlite3.OperationalError:
                    return []
            else:
                rows = db.execute(f"SELECT item_id, substr(body,1,160) AS snippet, 0 AS score FROM search WHERE body LIKE ? AND source IN ({marks}) LIMIT ?",
                                  (f"%{query}%", *sources, limit)).fetchall()
            return [dict(r) for r in rows]

    # ---- shelf ----------------------------------------------------------
    def shelve(self, sprite_name, family, mode, tools, checkpoint_id=None, comment=None, recipe_sha256=None, rescued=True):
        now = stamp()
        with self.connect() as db:
            row = db.execute("SELECT tools_json FROM shelves WHERE sprite_name=? AND family=?", (sprite_name, family)).fetchone()
            merged = {**(json.loads(row["tools_json"]) if row else {}), **tools}
            db.execute("""
                INSERT INTO shelves(sprite_name, family, mode, checkpoint_id, comment, tools_json, recipe_sha256,
                                    files_rescued, last_woken, created_at, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(sprite_name, family) DO UPDATE SET
                    mode=excluded.mode, tools_json=excluded.tools_json, last_woken=excluded.last_woken,
                    checkpoint_id=COALESCE(excluded.checkpoint_id, shelves.checkpoint_id),
                    comment=COALESCE(excluded.comment, shelves.comment),
                    recipe_sha256=COALESCE(excluded.recipe_sha256, shelves.recipe_sha256),
                    files_rescued=shelves.files_rescued + excluded.files_rescued, updated_at=excluded.updated_at
            """, (sprite_name, family, mode, checkpoint_id, comment, json.dumps(merged), recipe_sha256,
                  1 if rescued else 0, now, now, now))

    def shelves(self):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM shelves ORDER BY family").fetchall()
        return [{**dict(r), "tools": json.loads(r["tools_json"])} for r in rows]

    # ---- lab ------------------------------------------------------------
    def lab_create(self, run_id, item_ids, magic_hex):
        now = stamp()
        with self.connect() as db:
            db.execute("INSERT INTO lab_runs(id, item_ids_json, magic_hex, status, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                       (run_id, json.dumps(item_ids), magic_hex, "queued", now, now))

    def lab_update(self, run_id, **fields):
        allowed = {"status", "transcript", "decoder", "test_result_json", "jev_json", "human_decision"}
        fields = {k: v for k, v in fields.items() if k in allowed}
        with self.connect() as db:
            db.execute(f"UPDATE lab_runs SET {', '.join(f'{k}=?' for k in fields)}, updated_at=? WHERE id=?",
                       (*fields.values(), stamp(), run_id))

    def lab_append(self, run_id, line):
        with self.connect() as db:
            db.execute("UPDATE lab_runs SET transcript = transcript || ? , updated_at=? WHERE id=?", (f"[{stamp()}] {line}\n", stamp(), run_id))

    def lab_get(self, run_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM lab_runs WHERE id=?", (run_id,)).fetchone()
        return dict(row) if row else None

    def lab_list(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT id, magic_hex, status, created_at FROM lab_runs ORDER BY created_at DESC LIMIT 50")]

    def add_method(self, family, name, tool, origin, promoted_by=None, magic_hex=None):
        with self.connect() as db:
            db.execute("INSERT INTO methods(family, name, tool, origin, promoted_by, magic_hex, created_at) VALUES (?,?,?,?,?,?,?)",
                       (family, name, tool, origin, promoted_by, magic_hex, stamp()))

    def methods(self, origin=None):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM methods WHERE (? IS NULL OR origin=?) ORDER BY id", (origin, origin))]

    def put_dossier(self, key, summary, sources):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO dossiers VALUES (?,?,?,?)", (key, summary, json.dumps(sources), stamp()))

    def dossier(self, key):
        with self.connect() as db:
            row = db.execute("SELECT * FROM dossiers WHERE key=?", (key,)).fetchone()
        return dict(row) if row else None
