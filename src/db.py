import os
import time
import uuid
import hashlib
import secrets
import sqlite3
from contextlib import contextmanager

from src import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    prefix TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    rate_limit INTEGER NOT NULL,
    created_at REAL NOT NULL,
    revoked_at REAL,
    last_used_at REAL
);

CREATE TABLE IF NOT EXISTS rate_limits (
    subject TEXT NOT NULL,
    window_start INTEGER NOT NULL,
    count INTEGER NOT NULL,
    PRIMARY KEY (subject, window_start)
);

CREATE TABLE IF NOT EXISTS signed_files (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    owner_type TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    filename TEXT NOT NULL UNIQUE,
    original_name TEXT NOT NULL,
    manifest_id TEXT,
    source_type TEXT,
    pixel_hash TEXT,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_signed_files_owner
    ON signed_files (owner_type, owner_id, created_at);

CREATE INDEX IF NOT EXISTS idx_signed_files_expiry
    ON signed_files (expires_at);
"""


def connect():
    directory = os.path.dirname(config.DB_PATH)
    if directory:
        os.makedirs(directory, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


@contextmanager
def connection():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction():
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def init_db():
    with connection() as conn:
        conn.executescript(SCHEMA)


def hash_key(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_api_key(name, rate_limit=None):
    token = "ck_" + secrets.token_urlsafe(32)
    limit = config.API_DEFAULT_RATE_LIMIT if rate_limit is None else int(rate_limit)
    with connection() as conn:
        cur = conn.execute(
            "INSERT INTO api_keys (name, prefix, key_hash, rate_limit, created_at) VALUES (?, ?, ?, ?, ?)",
            (name, token[:10], hash_key(token), limit, time.time()),
        )
        key_id = cur.lastrowid
    return key_id, token


def authenticate(token):
    if not token or not token.startswith("ck_") or len(token) > 200:
        return None
    with connection() as conn:
        row = conn.execute(
            "SELECT * FROM api_keys WHERE key_hash = ? AND revoked_at IS NULL",
            (hash_key(token),),
        ).fetchone()
        if row is None:
            return None
        now = time.time()
        if row["last_used_at"] is None or now - row["last_used_at"] > 60:
            conn.execute("UPDATE api_keys SET last_used_at = ? WHERE id = ?", (now, row["id"]))
        return dict(row)


def list_api_keys():
    with connection() as conn:
        rows = conn.execute(
            "SELECT id, name, prefix, rate_limit, created_at, revoked_at, last_used_at FROM api_keys ORDER BY id"
        ).fetchall()
    return [dict(r) for r in rows]


def revoke_api_key(key_id):
    with connection() as conn:
        cur = conn.execute(
            "UPDATE api_keys SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
            (time.time(), key_id),
        )
        return cur.rowcount > 0


def rate_limit_hit(subject, limit, cost=1, window=60):
    now = time.time()
    window_start = int(now) - int(now) % window
    reset = window_start + window
    retry_after = max(reset - int(now), 1)
    with transaction() as conn:
        row = conn.execute(
            "SELECT count FROM rate_limits WHERE subject = ? AND window_start = ?",
            (subject, window_start),
        ).fetchone()
        used = row["count"] if row else 0
        if used + cost > limit:
            return {
                "allowed": False,
                "limit": limit,
                "remaining": max(limit - used, 0),
                "reset": reset,
                "retry_after": retry_after,
                "cost": cost,
            }
        conn.execute(
            "INSERT INTO rate_limits (subject, window_start, count) VALUES (?, ?, ?) "
            "ON CONFLICT(subject, window_start) DO UPDATE SET count = count + excluded.count",
            (subject, window_start, cost),
        )
    return {
        "allowed": True,
        "limit": limit,
        "remaining": limit - used - cost,
        "reset": reset,
        "retry_after": retry_after,
        "cost": cost,
    }


def purge_rate_limits(older_than_window):
    with connection() as conn:
        cur = conn.execute("DELETE FROM rate_limits WHERE window_start < ?", (older_than_window,))
        return cur.rowcount


def add_file(
    kind,
    owner_type,
    owner_id,
    filename,
    original_name,
    manifest_id=None,
    source_type=None,
    pixel_hash=None,
    ttl=None,
):
    now = time.time()
    row = {
        "id": uuid.uuid4().hex,
        "kind": kind,
        "owner_type": owner_type,
        "owner_id": owner_id,
        "filename": filename,
        "original_name": original_name,
        "manifest_id": manifest_id,
        "source_type": source_type,
        "pixel_hash": pixel_hash,
        "created_at": now,
        "expires_at": now + (config.FILE_TTL if ttl is None else ttl),
    }
    with connection() as conn:
        conn.execute(
            "INSERT INTO signed_files (id, kind, owner_type, owner_id, filename, original_name, "
            "manifest_id, source_type, pixel_hash, created_at, expires_at) "
            "VALUES (:id, :kind, :owner_type, :owner_id, :filename, :original_name, "
            ":manifest_id, :source_type, :pixel_hash, :created_at, :expires_at)",
            row,
        )
    return row


def get_file(file_id):
    with connection() as conn:
        row = conn.execute("SELECT * FROM signed_files WHERE id = ?", (file_id,)).fetchone()
    return dict(row) if row else None


def get_file_by_name(filename):
    with connection() as conn:
        row = conn.execute("SELECT * FROM signed_files WHERE filename = ?", (filename,)).fetchone()
    return dict(row) if row else None


def list_files(owner_type, owner_id, kind="image", limit=100):
    with connection() as conn:
        rows = conn.execute(
            "SELECT * FROM signed_files WHERE owner_type = ? AND owner_id = ? AND kind = ? "
            "AND expires_at > ? ORDER BY created_at DESC LIMIT ?",
            (owner_type, owner_id, kind, time.time(), limit),
        ).fetchall()
    return [dict(r) for r in rows]


def delete_file(file_id):
    with connection() as conn:
        conn.execute("DELETE FROM signed_files WHERE id = ?", (file_id,))


def expired_files(now=None):
    now = time.time() if now is None else now
    with connection() as conn:
        rows = conn.execute("SELECT * FROM signed_files WHERE expires_at <= ?", (now,)).fetchall()
    return [dict(r) for r in rows]


def all_files():
    with connection() as conn:
        rows = conn.execute("SELECT id, filename, created_at FROM signed_files").fetchall()
    return [dict(r) for r in rows]
