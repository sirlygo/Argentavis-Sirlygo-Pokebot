"""Shared test setup: every test gets an empty database and fresh bot state."""
from __future__ import annotations

import asyncio
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import db  # noqa: E402

db.LEGACY_USER_DIR = os.path.join(ROOT, "tests", "_no_legacy_users")
db.reset_connection(os.path.join(ROOT, "tests", "_session.db"))

import battle  # noqa: E402
import encounters  # noqa: E402
import main  # noqa: E402
import persist  # noqa: E402
import slash_commands  # noqa: E402
from discobot_modules import action_timers  # noqa: E402

from fakes import FakeClient, FakeGuild, FakeMember, Harness  # noqa: E402


def arun(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def fresh_state(tmp_path, monkeypatch):
    import dex_view

    async def no_download(url):  # tests never touch the network; the Pokédex draws a placeholder
        return None
    monkeypatch.setattr(dex_view, "_download", no_download)
    monkeypatch.setattr(dex_view, "SPRITE_DIR", str(tmp_path / "sprites"))
    db.reset_connection(str(tmp_path / "test.db"))
    battle.ACTIVE_SESSIONS.clear()
    battle.USER_SESSIONS.clear()
    battle._SPRITE_MISSES.clear()
    encounters.LIVE.clear()
    encounters._last_spawn.clear()
    encounters._next_timed.clear()
    encounters._last_chat.clear()
    persist._TRACKED.clear()
    action_timers.active_timers.clear()
    db.set_scope(db.GLOBAL_SCOPE)
    yield
    db.connection().close()


@pytest.fixture
def guild():
    return FakeGuild()


@pytest.fixture
def client(guild):
    return FakeClient([guild])


@pytest.fixture
def bot(client, guild):
    return Harness(main.client.tree, client, guild)


@pytest.fixture
def ash():
    return FakeMember(111, "Ash", admin=True)


@pytest.fixture
def gary():
    return FakeMember(222, "Gary")
