"""
Storage for the bot.

Player profiles, server settings and live buttons (battles, wild Pokémon,
trades...) are kept in one SQLite file, data/mewbot.db by default (set the
MEWBOT_DB environment variable to move it). SQLite ships with Python, so
there is nothing to install or host, and every write is a small transaction,
so a crash or power cut can't leave half-written profiles behind.

Profiles can be shared by every server (the default) or kept separate per
server (an option in /setup). Code just uses USERS[uid]: which set of
profiles that means is decided by the "profile scope" of the current task,
set from the server an interaction or message came from (see use_guild).

Item data in data/items/*.json is read-only and stays in plain files.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
import sqlite3
import threading
from typing import Dict, Iterator, List, Optional, Tuple

from frequency_cache import Frequency_Cache

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "data", "mewbot.db")
LEGACY_USER_DIR = os.path.join(BASE_DIR, "data", "users")

GLOBAL_SCOPE = ""
_scope: contextvars.ContextVar[str] = contextvars.ContextVar("profile_scope", default=GLOBAL_SCOPE)


# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------

class Database:
    def __init__(self, path: str):
        self.path = path
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.lock = threading.RLock()
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                scope TEXT NOT NULL,
                uid   INTEGER NOT NULL,
                data  TEXT NOT NULL,
                PRIMARY KEY (scope, uid)
            );
            CREATE TABLE IF NOT EXISTS guilds (
                guild_id INTEGER PRIMARY KEY,
                data     TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS live_views (
                kind       TEXT NOT NULL,
                message_id INTEGER NOT NULL,
                channel_id INTEGER,
                data       BLOB NOT NULL,
                updated    REAL NOT NULL,
                PRIMARY KEY (kind, message_id)
            );
            CREATE TABLE IF NOT EXISTS meta (
                key   TEXT PRIMARY KEY,
                value TEXT
            );
            """
        )

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self.lock:
            return self.conn.execute(sql, params)

    def fetchall(self, sql: str, params: tuple = ()) -> List[tuple]:
        with self.lock:
            return self.conn.execute(sql, params).fetchall()

    def fetchone(self, sql: str, params: tuple = ()) -> Optional[tuple]:
        with self.lock:
            return self.conn.execute(sql, params).fetchone()

    def get_meta(self, key: str) -> Optional[str]:
        row = self.fetchone("SELECT value FROM meta WHERE key=?", (key,))
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))

    def close(self) -> None:
        with self.lock:
            self.conn.close()


_db: Optional[Database] = None


def connection() -> Database:
    global _db
    if _db is None:
        _db = Database(os.environ.get("MEWBOT_DB") or DEFAULT_DB_PATH)
        _migrate_legacy_users(_db)
    return _db


def reset_connection(path: Optional[str] = None) -> Database:
    """Open a different database file (used by the tests)."""
    global _db
    if _db is not None:
        _db.close()
    if path is not None:
        os.environ["MEWBOT_DB"] = path
    _db = None
    USERS.clear_cache()
    import guild_config
    guild_config.clear_cache()
    return connection()


def _migrate_legacy_users(database: Database) -> None:
    """Import the old data/users/<id>.json profiles once."""
    if database.get_meta("legacy_users_imported"):
        return
    imported = 0
    if os.path.isdir(LEGACY_USER_DIR):
        for name in os.listdir(LEGACY_USER_DIR):
            if not name.endswith(".json"):
                continue
            try:
                uid = int(name[:-5])
                with open(os.path.join(LEGACY_USER_DIR, name), encoding="utf-8") as f:  # noqa: PTH123
                    data = json.load(f)
            except (ValueError, OSError):
                continue
            database.execute("INSERT OR IGNORE INTO users (scope, uid, data) VALUES (?, ?, ?)",
                             (GLOBAL_SCOPE, uid, json.dumps(data)))
            imported += 1
    database.set_meta("legacy_users_imported", str(imported))
    if imported:
        print(f"Imported {imported} profile(s) from data/users/ into the database.")


# ---------------------------------------------------------------------------
# Profile scope (shared vs per-server profiles)
# ---------------------------------------------------------------------------

def current_scope() -> str:
    return _scope.get()


def set_scope(scope: Optional[str]) -> None:
    _scope.set(scope or GLOBAL_SCOPE)


def scope_for_guild(guild_id: Optional[int]) -> str:
    if guild_id is None:
        return GLOBAL_SCOPE
    import guild_config  # local import: guild_config uses this module for storage
    return str(guild_id) if guild_config.get(guild_id).get("separate_profiles") else GLOBAL_SCOPE


def use_guild(guild_id: Optional[int]) -> str:
    """Use the profiles that belong to this server for the rest of this task."""
    scope = scope_for_guild(guild_id)
    _scope.set(scope)
    return scope


@contextlib.contextmanager
def scoped(scope: Optional[str]) -> Iterator[None]:
    token = _scope.set(scope or GLOBAL_SCOPE)
    try:
        yield
    finally:
        _scope.reset(token)


# ---------------------------------------------------------------------------
# User profiles
# ---------------------------------------------------------------------------

class UserStore:
    """
    Dictionary-like access to player profiles in the current scope.

    USERS[uid] returns the profile dict (cached, edit it in place), and
    USERS.save_item(uid) writes it to the database.
    """

    def __init__(self):
        self.cache: Dict[Tuple[str, int], dict] = {}

    def _key(self, uid) -> Tuple[str, int]:
        return current_scope(), int(uid)

    def clear_cache(self) -> None:
        self.cache.clear()

    def __contains__(self, uid) -> bool:
        try:
            key = self._key(uid)
        except (TypeError, ValueError):
            return False
        if key in self.cache:
            return True
        return connection().fetchone("SELECT 1 FROM users WHERE scope=? AND uid=?", key) is not None

    def __getitem__(self, uid) -> dict:
        key = self._key(uid)
        if key not in self.cache:
            row = connection().fetchone("SELECT data FROM users WHERE scope=? AND uid=?", key)
            if row is None:
                raise KeyError(uid)
            self.cache[key] = json.loads(row[0])
        return self.cache[key]

    def __setitem__(self, uid, data: dict) -> None:
        self.cache[self._key(uid)] = data

    def get(self, uid, default=None):
        try:
            return self[uid]
        except KeyError:
            return default

    def save_item(self, uid) -> None:
        key = self._key(uid)
        data = self.cache.get(key)
        if data is None:
            return
        connection().execute("INSERT OR REPLACE INTO users (scope, uid, data) VALUES (?, ?, ?)",
                             (key[0], key[1], json.dumps(data)))

    def save_items(self) -> None:
        database = connection()
        with database.lock:
            database.execute("BEGIN")
            try:
                for (scope, uid), data in self.cache.items():
                    database.execute("INSERT OR REPLACE INTO users (scope, uid, data) VALUES (?, ?, ?)",
                                     (scope, uid, json.dumps(data)))
                database.execute("COMMIT")
            except Exception:
                database.execute("ROLLBACK")
                raise

    def delete(self, uid) -> None:
        key = self._key(uid)
        self.cache.pop(key, None)
        connection().execute("DELETE FROM users WHERE scope=? AND uid=?", key)

    def all_items(self) -> List[Tuple[int, dict]]:
        """Every profile in the current scope (for leaderboards)."""
        scope = current_scope()
        out: Dict[int, dict] = {}
        for uid, data in connection().fetchall("SELECT uid, data FROM users WHERE scope=?", (scope,)):
            out[uid] = json.loads(data)
        for (s, uid), data in self.cache.items():
            if s == scope:
                out[uid] = data
        return list(out.items())


USERS = UserStore()
ITEMS = Frequency_Cache(200, os.path.join(BASE_DIR, "data", "items") + os.sep)


def save_db():
    print("Saving databases...")
    USERS.save_items()
