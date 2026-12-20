"""SQLite helpers. One connection per thread, WAL mode, busy timeout."""
import os
import sqlite3
import threading

from common import DATA_DIR, DB_PATH  # noqa: F401 (DB_PATH re-exported)

_local = threading.local()
_init_lock = threading.Lock()
_write_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS nodes(
  id INTEGER PRIMARY KEY,
  parent_id INTEGER,
  name TEXT NOT NULL,
  kind INTEGER NOT NULL,
  size INTEGER NOT NULL DEFAULT 0,
  psize INTEGER NOT NULL DEFAULT 0,
  files INTEGER NOT NULL DEFAULT 0,
  dirs INTEGER NOT NULL DEFAULT 0,
  mtime REAL, ctime REAL, atime REAL,
  nlink INTEGER DEFAULT 1,
  flags INTEGER NOT NULL DEFAULT 0,
  category TEXT,
  rank TEXT,
  protect INTEGER NOT NULL DEFAULT 0,
  rule TEXT,
  extra TEXT,
  unit TEXT
);
CREATE TABLE IF NOT EXISTS errors(id INTEGER PRIMARY KEY, path TEXT, err TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS units(path TEXT PRIMARY KEY, done INTEGER DEFAULT 0, psize INTEGER DEFAULT 0, files INTEGER DEFAULT 0, ts REAL);
CREATE TABLE IF NOT EXISTS hardlinks(dev INTEGER, ino INTEGER, PRIMARY KEY(dev, ino));
CREATE TABLE IF NOT EXISTS projects(path TEXT PRIMARY KEY, name TEXT, psize INTEGER, files INTEGER, is_git INTEGER, dirty INTEGER, last_commit REAL, branch TEXT, dirty_files INTEGER, has_node_modules INTEGER, last_active REAL, kind TEXT, sys_path TEXT);
CREATE TABLE IF NOT EXISTS apps(bundle_id TEXT PRIMARY KEY, name TEXT, path TEXT, version TEXT, psize INTEGER, files INTEGER, mtime REAL, ctime REAL, last_used REAL, use_count INTEGER, running INTEGER, running_pids TEXT, services TEXT, related_json TEXT, executable TEXT, is_system INTEGER, vendor TEXT, node_id INTEGER, rule TEXT, info TEXT);
CREATE TABLE IF NOT EXISTS dup_groups(id INTEGER PRIMARY KEY, hash TEXT, size INTEGER, count INTEGER, wasted INTEGER, name TEXT, category TEXT);
CREATE TABLE IF NOT EXISTS dup_members(group_id INTEGER, node_id INTEGER, PRIMARY KEY(group_id, node_id));
CREATE TABLE IF NOT EXISTS basket(id INTEGER PRIMARY KEY, node_id INTEGER, action TEXT, path TEXT, added_at REAL, unlock INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS journal(id INTEGER PRIMARY KEY, batch_id TEXT, ts REAL, op TEXT, node_id INTEGER, original_path TEXT, trash_name TEXT, psize INTEGER, lsize INTEGER, rank TEXT, category TEXT, rule TEXT, name TEXT, status TEXT, restored_at REAL, deleted_at REAL, message TEXT);
CREATE TABLE IF NOT EXISTS actions(id TEXT PRIMARY KEY, title TEXT, description TEXT, path TEXT, psize INTEGER, rank TEXT, protect INTEGER, category TEXT, rule TEXT, details TEXT, enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS dup_hash_cache(path TEXT PRIMARY KEY, size INTEGER, mtime REAL, phash TEXT, hash TEXT);
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_nodes_parent ON nodes(parent_id);
CREATE INDEX IF NOT EXISTS idx_nodes_name ON nodes(name);
CREATE INDEX IF NOT EXISTS idx_nodes_psize ON nodes(psize);
CREATE INDEX IF NOT EXISTS idx_nodes_rank ON nodes(rank);
CREATE INDEX IF NOT EXISTS idx_nodes_cat ON nodes(category);
CREATE INDEX IF NOT EXISTS idx_nodes_mtime ON nodes(mtime);
CREATE INDEX IF NOT EXISTS idx_nodes_kind ON nodes(kind);
CREATE INDEX IF NOT EXISTS idx_nodes_rule ON nodes(rule);
CREATE UNIQUE INDEX IF NOT EXISTS idx_nodes_pn ON nodes(parent_id, name);
CREATE INDEX IF NOT EXISTS idx_journal_status ON journal(status);
"""


def ensure_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)


def connect():
    conn = getattr(_local, "conn", None)
    if conn is not None:
        return conn
    ensure_data_dir()
    conn = sqlite3.connect(DB_PATH, timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA cache_size=-48000")
    _local.conn = conn
    return conn


def reset_thread_connection():
    conn = getattr(_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
    _local.conn = None


def init_schema(conn=None):
    conn = conn or connect()
    with _init_lock:
        conn.executescript(SCHEMA)


def create_indexes(conn):
    conn.executescript(INDEXES)


class write_tx:
    """Serialized write transaction on the current thread's connection."""

    def __init__(self, conn=None):
        self.conn = conn or connect()

    def __enter__(self):
        _write_lock.acquire()
        try:
            self.conn.execute("BEGIN IMMEDIATE")
        except Exception:
            _write_lock.release()
            raise
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self.conn.execute("COMMIT")
            else:
                self.conn.execute("ROLLBACK")
        finally:
            _write_lock.release()
        return False


def meta_get(key, default=None, conn=None):
    conn = conn or connect()
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    if row is None:
        return default
    return row["value"]


def meta_set(key, value, conn=None):
    conn = conn or connect()
    conn.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))


def table_empty(conn=None):
    conn = conn or connect()
    try:
        row = conn.execute("SELECT COUNT(*) AS c FROM nodes").fetchone()
        return row["c"] == 0
    except sqlite3.OperationalError:
        return True
