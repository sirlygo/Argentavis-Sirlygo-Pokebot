"""
Keeps buttons working across restarts.

Anything with buttons that lives longer than a moment (wild Pokémon,
battles, battle challenges, trades) saves its state here whenever it
changes. When the bot starts, main.py calls restore_all(), which rebuilds
each one and re-attaches its buttons to the original message.

Things that expire (a wild Pokémon fleeing, a challenge timing out, an idle
battle) are checked by sweep_loop() every few seconds instead of using
discord.py view timeouts, which don't survive a restart.
"""
from __future__ import annotations

import asyncio
import pickle
import time
import traceback
from typing import Awaitable, Callable, Dict, List, Optional, Protocol, Tuple

import db

SWEEP_EVERY = 10  # seconds


class Expiring(Protocol):
    expires_at: float

    async def expire(self) -> None: ...


# kind -> function(client, message_id, channel_id, state) that rebuilds it
_RESTORERS: Dict[str, Callable[[object, int, Optional[int], dict], Awaitable[None]]] = {}
_TRACKED: List[Expiring] = []


def restorer(kind: str):
    """Decorator: register how to rebuild a saved view of this kind."""
    def wrap(func):
        _RESTORERS[kind] = func
        return func
    return wrap


def save(kind: str, message_id: int, channel_id: Optional[int], state: dict) -> None:
    blob = pickle.dumps(state, protocol=pickle.HIGHEST_PROTOCOL)
    db.connection().execute(
        "INSERT OR REPLACE INTO live_views (kind, message_id, channel_id, data, updated) VALUES (?, ?, ?, ?, ?)",
        (kind, message_id, channel_id, blob, time.time()),
    )


def delete(kind: str, message_id: Optional[int]) -> None:
    if message_id is None:
        return
    db.connection().execute("DELETE FROM live_views WHERE kind=? AND message_id=?", (kind, message_id))


def load(kind: str) -> List[Tuple[int, Optional[int], dict]]:
    rows = db.connection().fetchall("SELECT message_id, channel_id, data FROM live_views WHERE kind=?", (kind,))
    out = []
    for message_id, channel_id, blob in rows:
        try:
            out.append((message_id, channel_id, pickle.loads(blob)))
        except Exception as error:  # saved by an incompatible version: drop it
            print(f"Dropping saved {kind} {message_id}: {error!r}")
            delete(kind, message_id)
    return out


async def restore_all(client) -> int:
    restored = 0
    for kind, func in _RESTORERS.items():
        for message_id, channel_id, state in load(kind):
            try:
                await func(client, message_id, channel_id, state)
                restored += 1
            except Exception:
                print(f"Couldn't restore {kind} {message_id}:")
                traceback.print_exc()
                delete(kind, message_id)
    return restored


# ---------------------------------------------------------------------------
# Expiry
# ---------------------------------------------------------------------------

def track(obj: Expiring) -> None:
    if obj not in _TRACKED:
        _TRACKED.append(obj)


def untrack(obj: Expiring) -> None:
    if obj in _TRACKED:
        _TRACKED.remove(obj)


def tracked() -> List[Expiring]:
    return list(_TRACKED)


async def sweep(now: Optional[float] = None) -> int:
    now = time.time() if now is None else now
    expired = 0
    for obj in list(_TRACKED):
        if obj.expires_at > now:
            continue
        untrack(obj)
        try:
            with db.scoped(getattr(obj, "scope", None)):
                await obj.expire()
            expired += 1
        except Exception:
            print(f"Error expiring {obj!r}:")
            traceback.print_exc()
    return expired


async def sweep_loop() -> None:
    while True:
        await asyncio.sleep(SWEEP_EVERY)
        await sweep()
