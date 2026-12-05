"""
Per-server settings, edited with the /setup dashboard.

Stored in the database (db.py). Settings saved by older versions in
data/guilds/<guild id>.json are picked up automatically.
"""
from __future__ import annotations

import json
import os
from typing import Dict, Optional

import db

LEGACY_GUILD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "guilds")

# Timed spawns: a wild Pokémon appears on its own about this often (seconds), whether or not anyone chats.
# The real gap is random, between half and one and a half times this.
TIMED_SPAWNS = {
    "timed_5": 5 * 60,
    "timed_10": 10 * 60,
    "timed_15": 15 * 60,
    "timed_30": 30 * 60,
    "timed_60": 60 * 60,
}
# Chat spawns: each message has this chance to make a wild Pokémon appear.
SPAWN_RATES = {
    "off": 0.0,
    **{key: 0.0 for key in TIMED_SPAWNS},
    "rare": 0.01,
    "normal": 0.02,
    "frequent": 0.05,
    "very_frequent": 0.10,
}
SPAWN_RATE_LABELS = {
    "off": "Off",
    "timed_5": "Timed: about every 5 minutes",
    "timed_10": "Timed: about every 10 minutes",
    "timed_15": "Timed: about every 15 minutes",
    "timed_30": "Timed: about every 30 minutes",
    "timed_60": "Timed: about every hour",
    "rare": "Rare (1% per message)",
    "normal": "Normal (2% per message)",
    "frequent": "Frequent (5% per message)",
    "very_frequent": "Very frequent (10% per message)",
}
SPAWN_COOLDOWNS = {0: "No cooldown", 30: "30 seconds", 60: "1 minute", 120: "2 minutes", 300: "5 minutes",
                   600: "10 minutes", 1800: "30 minutes"}
BP_PER_MESSAGE = (0, 1, 2, 3, 5, 10)

DEFAULTS = {
    "spawn_channels": [],     # where wild Pokémon appear; empty = wherever people chat
    "battle_channel": None,   # where trainer battles are posted; None = where /battle was used
    "spawn_rate": "timed_10",  # a key of SPAWN_RATE_LABELS: timed spawns or a chance per chat message
    "spawn_cooldown": 0,      # minimum seconds between two spawns
    "bp_per_message": 1,
    "ping_role": None,        # role pinged when a shiny or legendary appears
    "channel_biomes": {},     # channel id (str) -> biome key, see spawns.BIOMES
    "timezone": "UTC",        # for day / night spawns
    "time_of_day": True,      # night brings out Dark and Ghost types, etc.
    "separate_profiles": False,  # True: this server has its own profiles, BP and Pokémon
    "category_id": None,      # category used by Quick Setup
    "created_channels": [],   # channels the bot made (the only ones it will ever delete)
    "gym_channel": None,      # where gym and League battles are posted; None = the battle channel
    "leaderboard_channel": None,  # Mew keeps a live leaderboard message here
    "leaderboard_message": None,
    "auction_channel": None,  # where /auction listings are posted; None = where the command was used
    "guides": {},             # "guide:channel_id" -> id of the intro message Mew posted there
    "channel_ids": {},        # wild / arena / center / gym / leaderboard / auction channels made by Quick Setup
    "names": {},              # custom Quick Setup names; empty = defaults
}

_cache: Dict[int, dict] = {}


def _defaults() -> dict:
    return json.loads(json.dumps(DEFAULTS))


def _load_legacy(guild_id: int) -> dict:
    try:
        with open(os.path.join(LEGACY_GUILD_DIR, f"{guild_id}.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def get(guild_id: Optional[int]) -> dict:
    if guild_id is None:
        return _defaults()
    if guild_id not in _cache:
        data = _defaults()
        row = db.connection().fetchone("SELECT data FROM guilds WHERE guild_id=?", (guild_id,))
        if row:
            data.update(json.loads(row[0]))
        else:
            legacy = _load_legacy(guild_id)
            if legacy:
                data.update(legacy)
                _cache[guild_id] = data
                save(guild_id)
        _cache[guild_id] = data
    return _cache[guild_id]


def save(guild_id: int) -> None:
    db.connection().execute("INSERT OR REPLACE INTO guilds (guild_id, data) VALUES (?, ?)",
                            (guild_id, json.dumps(get(guild_id))))


def update(guild_id: int, **changes) -> dict:
    config = get(guild_id)
    config.update(changes)
    save(guild_id)
    return config


def clear_cache() -> None:
    _cache.clear()


def spawn_probability(guild_id: Optional[int]) -> float:
    """Chance that one chat message makes a wild Pokémon appear (0 when spawns are timed or off)."""
    return SPAWN_RATES.get(get(guild_id).get("spawn_rate", "normal"), 0.02)


def timed_interval(guild_id: Optional[int]) -> Optional[int]:
    """Average seconds between timed spawns, or None when this server spawns on chat (or not at all)."""
    if guild_id is None:
        return None
    return TIMED_SPAWNS.get(get(guild_id).get("spawn_rate", "normal"))


def channel_biome(guild_id: Optional[int], channel_id: Optional[int]) -> str:
    if guild_id is None or channel_id is None:
        return "mixed"
    return get(guild_id).get("channel_biomes", {}).get(str(channel_id), "mixed")
