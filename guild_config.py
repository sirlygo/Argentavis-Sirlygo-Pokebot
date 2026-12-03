"""
Per-server settings, edited with the /setup dashboard.

Stored as data/guilds/<guild id>.json.
"""
from __future__ import annotations

import json
import os
from typing import Dict, Optional

GUILD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "guilds")

SPAWN_RATES = {
    "off": 0.0,
    "rare": 0.01,
    "normal": 0.02,
    "frequent": 0.05,
    "very_frequent": 0.10,
}
SPAWN_RATE_LABELS = {
    "off": "Off",
    "rare": "Rare (1% per message)",
    "normal": "Normal (2% per message)",
    "frequent": "Frequent (5% per message)",
    "very_frequent": "Very frequent (10% per message)",
}

DEFAULTS = {
    "spawn_channels": [],     # where wild Pokémon appear; empty = wherever people chat
    "battle_channel": None,   # where trainer battles are posted; None = where /battle was used
    "spawn_rate": "normal",
    "bp_per_message": 1,
    "category_id": None,      # category used by Quick Setup
    "created_channels": [],   # channels the bot made (the only ones it will ever delete)
    "channel_ids": {},        # wild / arena / center channels made by Quick Setup
    "names": {},              # custom Quick Setup names; empty = defaults
}

_cache: Dict[int, dict] = {}


def _path(guild_id: int) -> str:
    return os.path.join(GUILD_DIR, f"{guild_id}.json")


def get(guild_id: Optional[int]) -> dict:
    if guild_id is None:
        return dict(DEFAULTS)
    if guild_id not in _cache:
        data = dict(DEFAULTS)
        try:
            with open(_path(guild_id), encoding="utf-8") as f:
                data.update(json.load(f))
        except (OSError, ValueError):
            pass
        _cache[guild_id] = data
    return _cache[guild_id]


def save(guild_id: int) -> None:
    os.makedirs(GUILD_DIR, exist_ok=True)
    with open(_path(guild_id), "w", encoding="utf-8") as f:
        json.dump(get(guild_id), f, indent=2)


def update(guild_id: int, **changes) -> dict:
    config = get(guild_id)
    config.update(changes)
    save(guild_id)
    return config


def spawn_probability(guild_id: Optional[int]) -> float:
    return SPAWN_RATES.get(get(guild_id).get("spawn_rate", "normal"), 0.02)
