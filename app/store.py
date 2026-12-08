import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


class Store:
    def __init__(self, path):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(descriptor)
        os.chmod(path, 0o600)
        for suffix in ["-wal", "-shm"]:
            if Path(path + suffix).exists():
                os.chmod(path + suffix, 0o600)
        with self.connection() as db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS schema_version(version INTEGER PRIMARY KEY);
            INSERT OR IGNORE INTO schema_version VALUES (1);
            CREATE TABLE IF NOT EXISTS drafts(
              id TEXT PRIMARY KEY, owner TEXT NOT NULL, tenant TEXT NOT NULL,
              payload TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS records(
              id TEXT PRIMARY KEY, draft_id TEXT NOT NULL UNIQUE, tenant TEXT NOT NULL,
              form TEXT NOT NULL, fields TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS requests(
              tenant TEXT NOT NULL, owner TEXT NOT NULL, at REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS request_time ON requests(at);
            """)
        os.chmod(path, 0o600)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def create(self, user, proposal, message, errors, trace):
        draft = dict(id=str(uuid.uuid4()), form=proposal.form, fields=proposal.fields,
                     instruction=message, errors=errors, status="needs_input" if errors else "ready",
                     version=1, created_at=time.time(), trace=trace, record_id=None)
        with self.connection() as db:
            db.execute("INSERT INTO drafts VALUES(?,?,?,?,?)", (draft["id"], user["sub"], user["tenant"], json.dumps(draft), draft["created_at"]))
        return draft

    def get(self, id, user):
        with self.connection() as db:
            row = db.execute("SELECT payload FROM drafts WHERE id=? AND owner=? AND tenant=?", (id, user["sub"], user["tenant"])).fetchone()
        return json.loads(row[0]) if row else None

    def list(self, user):
        with self.connection() as db:
            return [json.loads(r[0]) for r in db.execute("SELECT payload FROM drafts WHERE owner=? AND tenant=? ORDER BY created DESC LIMIT 50", (user["sub"], user["tenant"]))]

    def change(self, id, user, version, allowed, mutate):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM drafts WHERE id=? AND owner=? AND tenant=?", (id, user["sub"], user["tenant"])).fetchone()
            if not row:
                return None
            draft = json.loads(row[0])
            if draft["version"] != version or draft["status"] not in allowed:
                raise ValueError("This entry changed. Refresh it before continuing.")
            mutate(draft, db)
            draft["version"] += 1
            db.execute("UPDATE drafts SET payload=? WHERE id=?", (json.dumps(draft), id))
            return draft

    def consume_budget(self, user, limit):
        now = time.time()
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM requests WHERE at<?", (now - 60,))
            count = db.execute("SELECT count(*) FROM requests WHERE tenant=? AND owner=?", (user["tenant"], user["sub"])).fetchone()[0]
            if count >= limit:
                return False
            db.execute("INSERT INTO requests VALUES(?,?,?)", (user["tenant"], user["sub"], now))
        return True
