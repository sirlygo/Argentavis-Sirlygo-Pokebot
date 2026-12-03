"""
Which wild Pokémon appear.

1. A rarity tier is rolled first, so legendaries stay rare no matter how
   many of them exist:
     common 55% · uncommon 30% · rare 13.4% · pseudo-legendary 1% ·
     legendary 0.5% (includes Ultra Beasts and Paradox Pokémon) · mythical 0.1%
2. Within the tier, each species is weighted by the channel's biome (set in
   /setup) and the time of day in the server's timezone: Dark and Ghost
   types come out at night, Grass and Bug types during the day.
"""
from __future__ import annotations

import datetime
import random
from dataclasses import dataclass
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

import classes
import dex
import guild_config

TIERS = (
    ("common", 55.0),
    ("uncommon", 30.0),
    ("rare", 13.4),
    ("pseudo", 1.0),
    ("legendary", 0.5),
    ("mythical", 0.1),
)
TIER_LABELS = {
    "common": "Common", "uncommon": "Uncommon", "rare": "Rare", "pseudo": "Very Rare",
    "legendary": "Legendary", "mythical": "Mythical",
}
TIER_EMOJI = {"common": "⚪", "uncommon": "🟢", "rare": "🔵", "pseudo": "🟣", "legendary": "🟡", "mythical": "🌈"}
PING_TIERS = {"pseudo", "legendary", "mythical"}

BIOMES: Dict[str, Tuple[str, str, Tuple[str, ...]]] = {
    # key: (label, emoji, favoured types)
    "mixed": ("Mixed (anything)", "🗺️", ()),
    "grassland": ("Grassland", "🌾", ("Normal", "Grass", "Bug", "Flying")),
    "forest": ("Forest", "🌲", ("Bug", "Grass", "Poison", "Fairy")),
    "water": ("Lake & Sea", "🌊", ("Water", "Ice", "Flying")),
    "mountain": ("Mountain", "⛰️", ("Rock", "Ground", "Fighting", "Dragon", "Flying")),
    "cave": ("Cave", "🕳️", ("Rock", "Ground", "Dark", "Ghost", "Poison")),
    "city": ("City", "🏙️", ("Normal", "Electric", "Steel", "Poison", "Psychic")),
    "volcano": ("Volcano", "🌋", ("Fire", "Rock", "Ground", "Dragon")),
    "tundra": ("Tundra", "🏔️", ("Ice", "Water", "Steel")),
    "mystic": ("Mystic Ruins", "🔮", ("Psychic", "Fairy", "Ghost", "Dragon")),
}
BIOME_BONUS = 5.0

PERIODS = {"day": ("Day", "☀️"), "night": ("Night", "🌙")}
NIGHT_TYPES = {"Dark": 3.0, "Ghost": 3.0, "Poison": 1.5}
DAY_TYPES = {"Grass": 1.5, "Bug": 1.5, "Fire": 1.3, "Normal": 1.2}

TIMEZONES = [
    "UTC", "America/Los_Angeles", "America/Denver", "America/Chicago", "America/New_York", "America/Anchorage",
    "Pacific/Honolulu", "America/Mexico_City", "America/Sao_Paulo",
    "Europe/London", "Europe/Berlin", "Europe/Athens", "Europe/Moscow", "Africa/Cairo", "Africa/Johannesburg",
    "Asia/Dubai", "Asia/Kolkata", "Asia/Bangkok", "Asia/Manila", "Asia/Shanghai", "Asia/Tokyo",
    "Australia/Perth", "Australia/Sydney", "Pacific/Auckland",
]


@dataclass
class Spawn:
    mon: classes.Individual
    tier: str
    biome: str
    period: str

    @property
    def pings(self) -> bool:
        return self.mon.shiny or self.tier in PING_TIERS

    def badge(self) -> str:
        label, emoji, _ = BIOMES.get(self.biome, BIOMES["mixed"])
        parts = [f"{TIER_EMOJI[self.tier]} {TIER_LABELS[self.tier]}"]
        if self.biome != "mixed":
            parts.append(f"{emoji} {label}")
        if self.period:
            parts.append(" ".join(reversed(PERIODS[self.period])))
        return " · ".join(parts)


# ---------------------------------------------------------------------------
# Tiers
# ---------------------------------------------------------------------------

def _stage(data: dict) -> int:
    stage, current = 0, data
    while current and current.get("prevo"):
        stage += 1
        current = dex.get_species(current["prevo"])
    return stage


def tier_of(data: dict) -> str:
    if data.get("mythical"):
        return "mythical"
    abilities = set((data.get("abilities") or {}).values())
    if data.get("legendary") or "Beast Boost" in abilities or abilities & {"Protosynthesis", "Quark Drive"}:
        return "legendary"
    if _stage(data) == 2 and sum(data["baseStats"].values()) >= 600:
        return "pseudo"
    rate = int(data.get("catch_rate", 45))
    if rate <= 45:
        return "rare"
    if rate <= 120:
        return "uncommon"
    return "common"


@lru_cache(maxsize=1)
def tier_table() -> Dict[str, List[classes.Species]]:
    table: Dict[str, List[classes.Species]] = {t: [] for t, _ in TIERS}
    for sid, data in dex.species_data().items():
        if dex.is_spawnable(data):
            table[tier_of(data)].append(classes.Species.load_index(sid))
    return table


# ---------------------------------------------------------------------------
# Time of day
# ---------------------------------------------------------------------------

def local_hour(tz_name: str, now: Optional[datetime.datetime] = None) -> int:
    now = now or datetime.datetime.now(datetime.timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return now.astimezone(ZoneInfo(tz_name)).hour
    except Exception:  # unknown zone or no tz database: fall back to UTC
        return now.astimezone(datetime.timezone.utc).hour


def period_for_hour(hour: int) -> str:
    return "night" if hour >= 20 or hour < 6 else "day"


def guild_period(guild_id: Optional[int], now: Optional[datetime.datetime] = None) -> str:
    config = guild_config.get(guild_id)
    if not config.get("time_of_day", True):
        return ""
    return period_for_hour(local_hour(config.get("timezone", "UTC"), now))


# ---------------------------------------------------------------------------
# Rolling a spawn
# ---------------------------------------------------------------------------

def species_weight(species: classes.Species, biome: str, period: str) -> float:
    weight = 1.0
    favoured = BIOMES.get(biome, BIOMES["mixed"])[2]
    if favoured and set(species.types) & set(favoured):
        weight *= BIOME_BONUS
    bonus = NIGHT_TYPES if period == "night" else DAY_TYPES if period == "day" else {}
    weight *= max([bonus.get(t, 1.0) for t in species.types] or [1.0])
    return weight


def roll_tier(rng: random.Random) -> str:
    names, weights = zip(*TIERS)
    return rng.choices(names, weights=weights)[0]


def roll(biome: str = "mixed", period: str = "", rng: Optional[random.Random] = None,
         tier: Optional[str] = None) -> Spawn:
    rng = rng or random
    tier = tier or roll_tier(rng)
    pool = tier_table()[tier] or tier_table()["common"]
    weights = [species_weight(s, biome, period) for s in pool]
    species = rng.choices(pool, weights=weights)[0]
    mon = classes.Individual(species, level=classes._wild_level(species),
                             held_item=classes.random_wild_item(rng))
    return Spawn(mon, tier, biome, period)


def roll_for_channel(guild_id: Optional[int], channel_id: Optional[int],
                     rng: Optional[random.Random] = None) -> Spawn:
    return roll(guild_config.channel_biome(guild_id, channel_id), guild_period(guild_id), rng)


def spawn_for(mon: classes.Individual, guild_id: Optional[int] = None, channel_id: Optional[int] = None) -> Spawn:
    """Wrap a specific Pokémon (e.g. from /admin spawn) as a Spawn."""
    return Spawn(mon, tier_of(mon.species.data), guild_config.channel_biome(guild_id, channel_id),
                 guild_period(guild_id))
