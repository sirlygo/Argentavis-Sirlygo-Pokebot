"""
Singles battle engine using Pokémon Showdown data and (mostly) Gen 9 mechanics.

This module has no Discord code so it can be tested on its own. battle.py
wraps it in an interactive Discord session.

Implemented:
- Gen 5+ damage formula: STAB, type chart, crits (stages), random roll,
  burn, weather, stat stages, many common abilities
- Accuracy/evasion stages, OHKO moves, fixed-damage moves, multi-hit moves
- Status: burn, paralysis, poison, bad poison, sleep, freeze (+ type immunities)
- Volatiles: flinch, confusion, protect, leech seed, focus energy,
  recharge (Hyper Beam), two-turn charge moves (Solar Beam, Fly, ...)
- Drain, recoil, self-destruct, healing moves, Rest, secondary effects,
  self stat changes (Close Combat, Draco Meteor, ...)
- Weather: sun, rain, sand, snow (from moves and abilities)
- PP and Struggle, switching, items (potions, status heals, Poké Balls),
  Gen 3-4 catch formula with shakes, fleeing formula
- Held items: Leftovers, Life Orb, Choice items, Focus Sash, Assault Vest,
  Eviolite, type boosters, berries and more (see HELD_ITEM_* below).
  Items used up in battle are reported in BattleMon.consumed_item.
- Battle gimmicks, each once per battle per side: Mega Evolution (holding the
  right Mega Stone), Z-Moves (holding a Z-Crystal) and Terastallizing (the
  Pokémon's Tera Type). Groudon and Kyogre with the Red/Blue Orb undergo
  Primal Reversion when they enter battle.
"""
from __future__ import annotations

import copy
import json
import math
import os
import random
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import classes
import dex

BOOST_STATS = ("atk", "def", "spa", "spd", "spe", "accuracy", "evasion")
BOOST_NAMES = {
    "atk": "Attack", "def": "Defense", "spa": "Sp. Atk", "spd": "Sp. Def", "spe": "Speed",
    "accuracy": "accuracy", "evasion": "evasiveness",
}
STATUS_NAMES = {
    "brn": "burned", "par": "paralyzed", "psn": "poisoned", "tox": "badly poisoned",
    "slp": "fast asleep", "frz": "frozen solid",
}
STATUS_TAGS = {"brn": "BRN", "par": "PAR", "psn": "PSN", "tox": "TOX", "slp": "SLP", "frz": "FRZ"}

SELF_TARGETS = {"self", "allySide", "allies", "adjacentAllyOrSelf", "adjacentAlly", "all", "foeSide"}
HALF_HEAL_MOVES = {"roost", "synthesis", "moonlight", "morningsun", "softboiled", "milkdrink", "slackoff",
                   "shoreup", "healorder", "lifedew", "junglehealing"}
HALF_HP_DAMAGE = {"superfang", "naturesmadness", "ruination"}
VARIABLE_POWER = {"lowkick", "grassknot", "flail", "reversal", "heavyslam", "heatcrash", "gyroball",
                  "electroball", "return", "frustration"}
WEATHER_MOVES = {"sunnyday": "sun", "raindance": "rain", "sandstorm": "sand", "snowscape": "snow", "hail": "snow"}
WEATHER_ABILITIES = {"Drought": "sun", "Drizzle": "rain", "Sand Stream": "sand", "Snow Warning": "snow",
                     "Orichalcum Pulse": "sun", "Desolate Land": "sun", "Primordial Sea": "rain"}
WEATHER_TEXT = {
    "sun": ("The sunlight turned harsh!", "The harsh sunlight faded."),
    "rain": ("It started to rain!", "The rain stopped."),
    "sand": ("A sandstorm kicked up!", "The sandstorm subsided."),
    "snow": ("It started to snow!", "The snow stopped."),
}
PINCH_ABILITIES = {"Overgrow": "Grass", "Blaze": "Fire", "Torrent": "Water", "Swarm": "Bug"}
ABSORB_ABILITIES = {
    "Levitate": ("Ground", None),
    "Flash Fire": ("Fire", None),
    "Water Absorb": ("Water", "heal"),
    "Dry Skin": ("Water", "heal"),
    "Storm Drain": ("Water", "spa"),
    "Volt Absorb": ("Electric", "heal"),
    "Lightning Rod": ("Electric", "spa"),
    "Motor Drive": ("Electric", "spe"),
    "Sap Sipper": ("Grass", "atk"),
    "Earth Eater": ("Ground", "heal"),
    "Well-Baked Body": ("Fire", "def"),
}
STATUS_IMMUNE_ABILITIES = {
    "slp": {"Insomnia", "Vital Spirit", "Sweet Veil", "Comatose", "Purifying Salt"},
    "par": {"Limber", "Comatose", "Purifying Salt"},
    "brn": {"Water Veil", "Water Bubble", "Thermal Exchange", "Comatose", "Purifying Salt"},
    "psn": {"Immunity", "Pastel Veil", "Comatose", "Purifying Salt"},
    "tox": {"Immunity", "Pastel Veil", "Comatose", "Purifying Salt"},
    "frz": {"Magma Armor", "Comatose", "Purifying Salt"},
}
CONTACT_STATUS_ABILITIES = {"Static": "par", "Flame Body": "brn", "Poison Point": "psn"}

# Held items ---------------------------------------------------------------
TYPE_BOOST_ITEMS = {
    "charcoal": "Fire", "mysticwater": "Water", "miracleseed": "Grass", "magnet": "Electric",
    "nevermeltice": "Ice", "blackbelt": "Fighting", "poisonbarb": "Poison", "softsand": "Ground",
    "sharpbeak": "Flying", "twistedspoon": "Psychic", "silverpowder": "Bug", "hardstone": "Rock",
    "spelltag": "Ghost", "dragonfang": "Dragon", "blackglasses": "Dark", "metalcoat": "Steel",
    "silkscarf": "Normal", "fairyfeather": "Fairy",
}
CHOICE_ITEMS = {"choiceband", "choicespecs", "choicescarf"}
STATUS_BERRIES = {
    "cheriberry": {"par"}, "chestoberry": {"slp"}, "pechaberry": {"psn", "tox"}, "rawstberry": {"brn"},
    "aspearberry": {"frz"},
}
PINCH_BERRIES = {"liechiberry": "atk", "ganlonberry": "def", "salacberry": "spe", "petayaberry": "spa",
                 "apicotberry": "spd"}
FLINCH_ITEMS = {"kingsrock", "razorfang"}
CRIT_ITEMS = {"scopelens", "razorclaw"}
UNREMOVABLE_ABILITIES = {"Sticky Hold"}

# Gimmicks ------------------------------------------------------------------
GIMMICKS = ("mega", "z", "tera")
GIMMICK_LABELS = {"mega": "Mega Evolve", "z": "Z-Move", "tera": "Terastallize"}
Z_MOVE_NAMES = {
    "Normal": "Breakneck Blitz", "Fighting": "All-Out Pummeling", "Flying": "Supersonic Skystrike",
    "Poison": "Acid Downpour", "Ground": "Tectonic Rage", "Rock": "Continental Crush", "Bug": "Savage Spin-Out",
    "Ghost": "Never-Ending Nightmare", "Steel": "Corkscrew Crash", "Fire": "Inferno Overdrive",
    "Water": "Hydro Vortex", "Grass": "Bloom Doom", "Electric": "Gigavolt Havoc", "Psychic": "Shattered Psyche",
    "Ice": "Subzero Slammer", "Dragon": "Devastating Drake", "Dark": "Black Hole Eclipse", "Fairy": "Twinkle Tackle",
}


def z_power(move: dict) -> int:
    """Z-Move power from the base move (the Gen 7 table)."""
    if move.get("ohko"):
        return 180
    if move.get("damage"):
        return 100
    bp = move.get("basePower") or 0
    if bp == 0:
        return 160  # variable-power moves (Low Kick, Gyro Ball...)
    for limit, power in ((55, 100), (65, 120), (75, 140), (85, 160), (95, 175), (100, 180), (110, 185),
                         (125, 190), (130, 195)):
        if bp <= limit:
            return power
    return 200


def z_move(move: dict) -> dict:
    """The Z-Move a damaging move turns into."""
    return {
        "id": "zmove", "num": 0, "name": Z_MOVE_NAMES.get(move["type"], "Z-Move"), "type": move["type"],
        "category": move["category"], "basePower": z_power(move), "accuracy": True, "pp": 1, "priority": 0,
        "flags": [f for f in move.get("flags", []) if f == "contact"], "target": "normal", "critRatio": 1,
        "isZ": True, "baseMove": move["name"],
    }


def _fixed_item(key: Optional[str]) -> bool:
    """Mega Stones and Z-Crystals can't be knocked off, stolen or swapped."""
    return bool(key) and default_item_lookup(key).get("category") in ("mega", "zcrystal")


def _always_spend(uid, key) -> bool:
    return True


@lru_cache(maxsize=None)
def default_item_lookup(key: str) -> dict:
    """Item data straight from data/items/<key>.json (the bot passes its own cached lookup)."""
    try:
        with open(os.path.join(dex.DATA_DIR, "items", f"{key}.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"name": key}


def stage_multiplier(stage: int) -> float:
    stage = max(-6, min(6, stage))
    return (2 + stage) / 2 if stage >= 0 else 2 / (2 - stage)


def accuracy_multiplier(stage: int) -> float:
    stage = max(-6, min(6, stage))
    return (3 + stage) / 3 if stage >= 0 else 3 / (3 - stage)


@dataclass
class Action:
    kind: str  # move, switch, item, run
    move_id: Optional[str] = None
    slot: Optional[int] = None
    item_key: Optional[str] = None
    gimmick: Optional[str] = None  # mega, z or tera


class BattleMon:
    def __init__(self, individual: classes.Individual, level: Optional[int] = None):
        self.individual = individual
        self.level = level or individual.level
        raw = individual.get_stats(self.level)
        self.stats = {classes.SD_KEY[k]: v for k, v in raw.items()}
        self.max_hp = self.stats["hp"]
        self.hp = self.max_hp
        self.status: Optional[str] = None
        self.sleep_turns = 0
        self.toxic_counter = 0
        self.ability = individual.ability
        self.types = list(individual.species.types)
        self.pp = {m: max(1, int(dex.get_move(m).get("pp", 5) * 8 / 5)) for m in individual.moves if dex.get_move(m)}
        self.participated = False
        self.faced: set = set()  # opposing BattleMons this one battled (for experience)
        self.item: Optional[str] = getattr(individual, "held_item", None) or None
        self.consumed_item: Optional[str] = None  # set when a berry, Focus Sash etc. is used up
        self.form = None  # Mega or Primal species while transformed
        self.gimmick: Optional[str] = None  # mega, primal, z or tera once used
        self.tera_type: str = getattr(individual, "tera_type", None) or self.types[0]
        self.terastallized = False
        self.original_types = list(self.types)  # its types before Terastallizing
        self.reset_volatiles()

    def reset_volatiles(self) -> None:
        self.boosts = {s: 0 for s in BOOST_STATS}
        self.confusion = 0
        self.flinch = False
        self.protect = False
        self.protect_streak = 0
        self.must_recharge = False
        self.charging: Optional[str] = None
        self.leech_seed = False
        self.focus_energy = False
        self.flash_fire = False
        self.choice_lock: Optional[str] = None
        self.toxic_counter = 1 if self.status == "tox" else 0

    @property
    def name(self) -> str:
        return self.individual.get_name()

    @property
    def species(self):
        return self.form or self.individual.species

    def form_label(self) -> str:
        """'Mega Charizard X', 'Primal Kyogre', or just the species name."""
        base = self.individual.species.name
        if self.form is None:
            return base
        forme = self.form.data.get("forme", "")
        if forme == "Primal":
            return f"Primal {base}"
        suffix = f" {forme.split('-')[-1]}" if "-" in forme else ""
        return f"Mega {base}{suffix}"

    def display(self) -> str:
        """Like Individual.display(), showing a Mega/Primal form and Tera Type."""
        ind = self.individual
        if self.form is None:
            text = ind.display()
        else:
            name = f"{ind.nickname} ({self.form_label()})" if ind.nickname else self.form_label()
            text = f"{name} {ind.gender_symbol()} Lv{self.level}{' ✨' if ind.shiny else ''}".replace("  ", " ")
        if self.terastallized:
            text += f" 💎{self.tera_type}"
        return text

    def stone(self) -> Optional[dict]:
        """Mega Stone / Primal Orb data if it's holding the one for its species."""
        if not self.item:
            return None
        data = default_item_lookup(self.item)
        if data.get("mega_species") and data.get("mega_base") == self.individual.species.name:
            return data
        return None

    def z_type(self) -> Optional[str]:
        return default_item_lookup(self.item).get("z_type") if self.item else None

    def change_form(self, species_id: str) -> bool:
        new = classes.Species.load_index(species_id)
        if new is None:
            return False
        shadow = copy.copy(self.individual)
        shadow.species = new
        raw = shadow.get_stats(self.level)
        stats = {classes.SD_KEY[k]: v for k, v in raw.items()}
        stats["hp"] = self.stats["hp"]  # forms keep their HP
        self.stats = stats
        self.form = new
        self.ability = new.data.get("abilities", {}).get("0", self.ability)
        self.original_types = list(new.types)
        if not self.terastallized:
            self.types = list(new.types)
        return True

    @property
    def fainted(self) -> bool:
        return self.hp <= 0

    def moves(self) -> List[dict]:
        return self.individual.get_move_objects()

    def has_pp(self) -> bool:
        return any(v > 0 for v in self.pp.values())

    def status_tag(self) -> str:
        return STATUS_TAGS.get(self.status, "")

    def hp_bar(self, width: int = 10) -> str:
        frac = self.hp / self.max_hp if self.max_hp else 0
        filled = int(round(frac * width))
        if self.hp > 0 and filled == 0:
            filled = 1
        color = "🟩" if frac > 0.5 else "🟨" if frac > 0.2 else "🟥"
        return color * filled + "⬛" * (width - filled)

    def damage(self, amount: int) -> int:
        amount = max(0, min(self.hp, int(amount)))
        self.hp -= amount
        return amount

    def heal(self, amount: int) -> int:
        if self.fainted:
            return 0
        before = self.hp
        self.hp = min(self.max_hp, self.hp + max(0, int(amount)))
        return self.hp - before

    @property
    def held(self) -> Optional[str]:
        """The held item if it currently has an effect (Klutz turns items off)."""
        if self.ability == "Klutz":
            return None
        return self.item

    def consume_item(self) -> Optional[str]:
        used = self.item
        if used:
            self.consumed_item = used
            self.item = None
        return used


class Side:
    def __init__(self, name: str, user_id: Optional[int], party: Sequence[classes.Individual], level: Optional[int] = None):
        self.name = name
        self.user_id = user_id
        self.mons = [BattleMon(ind, level) for ind in party]
        self.active_index = next((i for i, m in enumerate(self.mons) if not m.fainted), 0)
        self.needs_switch = False
        self.escape_attempts = 0
        self.gimmicks_used: set = set()

    @property
    def active(self) -> BattleMon:
        return self.mons[self.active_index]

    @property
    def is_ai(self) -> bool:
        return self.user_id is None

    def alive(self) -> List[int]:
        return [i for i, m in enumerate(self.mons) if not m.fainted]

    def can_switch_to(self, slot: int) -> bool:
        return 0 <= slot < len(self.mons) and slot != self.active_index and not self.mons[slot].fainted


class BattleEngine:
    def __init__(
        self,
        side_a: Side,
        side_b: Side,
        battle_type: str = "trainer",
        spend_item: Optional[Callable[[int, str], bool]] = None,
        item_lookup: Optional[Callable[[str], dict]] = None,
    ):
        self.sides = [side_a, side_b]
        self.battle_type = battle_type
        self.spend_item = spend_item or _always_spend
        self.item_lookup = item_lookup or default_item_lookup
        self.turn = 1
        self.weather: Optional[str] = None
        self.weather_turns = 0
        self.finished = False
        self.winner: Optional[int] = None
        self.caught: Optional[classes.Individual] = None
        self.caught_ball: Optional[str] = None
        self.fled = False
        self.knockouts: List[Tuple[int, BattleMon]] = []  # (side that fainted, mon)
        self.log: List[str] = []

    # ------------------------------------------------------------------ setup
    def start(self) -> List[str]:
        out: List[str] = []
        for idx, side in enumerate(self.sides):
            out.append(f"{side.name} sent out {side.active.display()}!" if not side.is_ai or self.battle_type != "wild"
                       else f"A wild {side.active.display()} appeared!")
        for idx in self._speed_order():
            out.extend(self._on_switch_in(idx))
        out.extend(self._all_item_triggers())
        self._mark_faced()
        self.log.extend(out)
        return out

    def _speed_order(self) -> List[int]:
        speeds = [self.effective_speed(s.active) for s in self.sides]
        if speeds[0] == speeds[1]:
            return random.sample([0, 1], 2)
        return [0, 1] if speeds[0] > speeds[1] else [1, 0]

    def _mark_faced(self) -> None:
        a, b = self.sides[0].active, self.sides[1].active
        if not a.fainted and not b.fainted:
            a.faced.add(b)
            b.faced.add(a)
            a.participated = True
            b.participated = True

    def _on_switch_in(self, side_idx: int) -> List[str]:
        out: List[str] = []
        mon = self.sides[side_idx].active
        foe = self.sides[1 - side_idx].active
        stone = mon.stone()
        if stone and mon.gimmick is None and stone["mega_species"].endswith("primal") and mon.change_form(stone["mega_species"]):
            mon.gimmick = "primal"
            out.append(f"✨ {mon.name}'s Primal Reversion! It reverted to its primal form!")
        if mon.ability == "Intimidate" and not foe.fainted:
            out.append(f"{mon.name}'s Intimidate cuts {foe.name}'s Attack!")
            out.extend(self._apply_boosts(foe, {"atk": -1}, source=mon))
        weather = WEATHER_ABILITIES.get(mon.ability)
        if weather and self.weather != weather:
            self.weather = weather
            self.weather_turns = 5
            out.append(f"[{mon.name}'s {mon.ability}] {WEATHER_TEXT[weather][0]}")
        return out

    # ---------------------------------------------------------------- helpers
    def effective_speed(self, mon: BattleMon) -> float:
        speed = mon.stats["spe"] * stage_multiplier(mon.boosts["spe"])
        if mon.status == "par":
            speed *= 0.5
        boosts = {"Swift Swim": "rain", "Chlorophyll": "sun", "Sand Rush": "sand", "Slush Rush": "snow"}
        if boosts.get(mon.ability) and boosts[mon.ability] == self.weather:
            speed *= 2
        if mon.held == "choicescarf":
            speed *= 1.5
        return speed

    def locked_action(self, side_idx: int) -> Optional[Action]:
        """Actions the player can't choose: recharging or finishing a two-turn move."""
        mon = self.sides[side_idx].active
        if mon.must_recharge:
            return Action("move", move_id="__recharge__")
        if mon.charging:
            return Action("move", move_id=mon.charging)
        return None

    def usable_moves(self, side_idx: int) -> List[dict]:
        mon = self.sides[side_idx].active
        moves = [m for m in mon.moves() if mon.pp.get(m["id"], 0) > 0]
        if mon.choice_lock and mon.held in CHOICE_ITEMS:
            locked = [m for m in moves if m["id"] == mon.choice_lock]
            if locked:
                return locked
        if mon.held == "assaultvest":
            moves = [m for m in moves if m["category"] != "Status"]
        return moves

    # -------------------------------------------------------------- gimmicks
    def gimmick_options(self, side_idx: int) -> List[str]:
        """Gimmicks the active Pokémon could use this turn."""
        side = self.sides[side_idx]
        mon = side.active
        if mon.fainted or mon.gimmick is not None or (self.battle_type == "wild" and side.is_ai):
            return []
        out = []
        stone = mon.stone()
        if "mega" not in side.gimmicks_used and stone and not stone["mega_species"].endswith("primal"):
            out.append("mega")
        ztype = mon.z_type()
        if "z" not in side.gimmicks_used and ztype and any(
                m["type"] == ztype and m["category"] != "Status" for m in self.usable_moves(side_idx)):
            out.append("z")
        if "tera" not in side.gimmicks_used:
            out.append("tera")
        return out

    def z_moves(self, side_idx: int) -> List[str]:
        """Ids of the moves that can become Z-Moves right now."""
        ztype = self.sides[side_idx].active.z_type()
        return [m["id"] for m in self.usable_moves(side_idx) if m["type"] == ztype and m["category"] != "Status"]

    def _mega_or_tera(self, idx: int, kind: str) -> List[str]:
        side = self.sides[idx]
        mon = side.active
        if kind not in self.gimmick_options(idx):
            return []
        side.gimmicks_used.add(kind)
        mon.gimmick = kind
        if kind == "mega":
            stone = mon.stone()
            mon.change_form(stone["mega_species"])
            out = [f"🧬 {mon.name}'s {stone['name']} is reacting to {side.name}'s Mega Ring!",
                   f"{mon.name} has Mega Evolved into **{mon.form_label()}**!"]
            out.extend(self._on_switch_in(idx))
            return out
        mon.terastallized = True
        mon.types = [mon.tera_type]
        return [f"💎 {mon.name} Terastallized into the **{mon.tera_type}** type!"]

    def stab(self, user: BattleMon, move_type: str) -> float:
        adaptability = user.ability == "Adaptability"
        native = move_type in user.original_types
        if user.terastallized and move_type == user.tera_type:
            if native:
                return 2.25 if adaptability else 2.0
            return 2.0 if adaptability else 1.5
        if native:
            return 2.0 if adaptability else 1.5
        return 1.0

    # ------------------------------------------------------------------- AI
    def choose_ai_action(self, side_idx: int) -> Action:
        locked = self.locked_action(side_idx)
        if locked:
            return locked
        me = self.sides[side_idx].active
        foe = self.sides[1 - side_idx].active
        options = self.usable_moves(side_idx)
        if not options:
            return Action("move", move_id="struggle")
        scored = []
        for move in options:
            score = self._estimate_move_value(me, foe, move)
            scored.append((score * random.uniform(0.85, 1.15), move))
        scored.sort(key=lambda e: e[0], reverse=True)
        best = scored[0][1]
        options = self.gimmick_options(side_idx)
        gimmick = None
        if "mega" in options:
            gimmick = "mega"
        elif "z" in options and foe.hp * 5 > foe.max_hp * 2:
            ztype = me.z_type()
            z_choices = [m for m in self.usable_moves(side_idx) if m["type"] == ztype and m["category"] != "Status"]
            if z_choices:
                best_z = max(z_choices, key=lambda m: self._estimate_move_value(me, foe, z_move(m)))
                if self._estimate_move_value(me, foe, z_move(best_z)) > 1.3 * self._estimate_move_value(me, foe, best):
                    best, gimmick = best_z, "z"
        elif "tera" in options and len(self.sides[side_idx].alive()) == 1:
            gimmick = "tera"
        return Action("move", move_id=best["id"], gimmick=gimmick)

    def _estimate_move_value(self, me: BattleMon, foe: BattleMon, move: dict) -> float:
        if move["category"] == "Status":
            if move.get("status") and not foe.status and self._can_status(foe, move["status"], move)[0]:
                return 45
            if move.get("boosts") and move.get("target") == "self" and max(me.boosts.values()) < 2:
                return 35
            if (move.get("heal") or move["id"] in HALF_HEAL_MOVES) and me.hp < me.max_hp / 2:
                return 70
            if move.get("volatileStatus") == "confusion" and not foe.confusion:
                return 25
            if move.get("volatileStatus") == "leechseed" and not foe.leech_seed and "Grass" not in foe.types:
                return 30
            return 5
        power = move.get("basePower") or 0
        if move["id"] in VARIABLE_POWER or move["id"] in HALF_HP_DAMAGE:
            power = 60
        if move.get("damage") == "level":
            power = me.level * 1.2
        elif isinstance(move.get("damage"), int):
            power = move["damage"]
        if move.get("ohko"):
            power = 60
        eff = self._effectiveness(move, foe)
        if self._ability_absorbs(foe, move["type"]):
            eff = 0
        if move["type"] == "Ground" and foe.held == "airballoon":
            eff = 0
        stab = self.stab(me, move["type"])
        atk = me.stats["atk"] if move["category"] == "Physical" else me.stats["spa"]
        acc = 100 if move.get("accuracy") is True else move.get("accuracy", 100)
        if move.get("flags") and "charge" in move["flags"] and self.weather != "sun":
            power *= 0.6
        if move.get("self", {}).get("volatileStatus") == "mustrecharge":
            power *= 0.7
        return power * eff * stab * atk / 100 * acc / 100

    def ai_forced_switch(self, side_idx: int) -> List[str]:
        side = self.sides[side_idx]
        choices = side.alive()
        if not choices:
            return []
        foe = self.sides[1 - side_idx].active
        best = max(choices, key=lambda i: max((self._estimate_move_value(side.mons[i], foe, m) for m in side.mons[i].moves()), default=0))
        return self.forced_switch(side_idx, best)

    # ------------------------------------------------------------- turn flow
    def forced_switch(self, side_idx: int, slot: int) -> List[str]:
        side = self.sides[side_idx]
        if not side.needs_switch or not side.can_switch_to(slot):
            return []
        out = [f"{side.name} sent out {side.mons[slot].individual.display()}!"]
        side.active_index = slot
        side.needs_switch = False
        side.active.reset_volatiles()
        out.extend(self._on_switch_in(side_idx))
        out.extend(self._all_item_triggers())
        self._mark_faced()
        self.log.extend(out)
        return out

    def pending_forced_switches(self) -> List[int]:
        return [i for i, s in enumerate(self.sides) if s.needs_switch]

    def run_turn(self, actions: Dict[int, Action]) -> List[str]:
        out: List[str] = [f"**Turn {self.turn}**"]
        for side in self.sides:
            side.active.protect = False
            side.active.flinch = False

        def order_key(item):
            idx, action = item
            if action.kind == "run":
                pri = 8
            elif action.kind == "switch":
                pri = 7
            elif action.kind == "item":
                pri = 6
            else:
                move = dex.get_move(action.move_id) if action.move_id not in ("__recharge__", None) else None
                pri = move.get("priority", 0) if move else 0
            return (pri, quick.get(idx, False), self.effective_speed(self.sides[idx].active), random.random())

        for idx in self._speed_order():
            action = actions.get(idx)
            if action and action.kind == "move" and action.gimmick in ("mega", "tera"):
                out.extend(self._mega_or_tera(idx, action.gimmick))

        quick = {}
        for idx, action in actions.items():
            mon = self.sides[idx].active
            if action.kind == "move" and mon.held == "quickclaw" and random.random() < 0.2:
                quick[idx] = True

        ordered = sorted(actions.items(), key=order_key, reverse=True)
        for idx, action in ordered:
            if self.finished:
                break
            side = self.sides[idx]
            if action.kind == "run":
                out.extend(self._try_flee(idx))
            elif action.kind == "switch":
                out.extend(self._do_switch(idx, action.slot))
            elif action.kind == "item":
                out.extend(self._use_item(idx, action.item_key))
            elif action.kind == "move":
                if side.active.fainted or side.needs_switch:
                    continue
                out.extend(self._use_move(idx, action.move_id, z=action.gimmick == "z"))
            out.extend(self._all_item_triggers())
            self._check_faints(out)
        if not self.finished:
            out.extend(self._end_of_turn())
            out.extend(self._all_item_triggers())
            self._check_faints(out)
        self.turn += 1
        self.log.extend(out)
        return out

    def _try_flee(self, idx: int) -> List[str]:
        side = self.sides[idx]
        if self.battle_type != "wild":
            return [f"{side.name} can't run from a trainer battle!"]
        side.escape_attempts += 1
        mine = self.effective_speed(side.active)
        theirs = max(1, self.effective_speed(self.sides[1 - idx].active))
        odds = (mine * 128 / theirs + 30 * side.escape_attempts) % 256
        if mine >= theirs or random.randint(0, 255) < odds:
            self.finished = True
            self.fled = True
            self.winner = None
            return [f"{side.name} got away safely!"]
        return ["Couldn't get away!"]

    def _do_switch(self, idx: int, slot: Optional[int]) -> List[str]:
        side = self.sides[idx]
        if slot is None or not side.can_switch_to(slot):
            return []
        out = [f"{side.name} withdrew {side.active.name}!"]
        side.active.reset_volatiles()
        side.active_index = slot
        out.append(f"{side.name} sent out {side.active.display()}!")
        out.extend(self._on_switch_in(idx))
        self._mark_faced()
        return out

    def _use_item(self, idx: int, item_key: Optional[str]) -> List[str]:
        side = self.sides[idx]
        if not item_key:
            return []
        item = self.item_lookup(item_key) or {"name": item_key}
        name = item.get("name", item_key)
        if "catch_rate" in item:
            if self.battle_type != "wild":
                return [f"{side.name} can't throw a {name} at another trainer's Pokémon!"]
            if side.user_id is not None and not self.spend_item(side.user_id, item_key):
                return [f"{side.name} doesn't have any {name}s left!"]
            return self._throw_ball(idx, item_key, item)
        mon = side.active
        if side.user_id is not None and not self.spend_item(side.user_id, item_key):
            return [f"{side.name} doesn't have a {name}!"]
        out = [f"{side.name} used a {name}!"]
        if item.get("battle_heal"):
            healed = mon.heal(item["battle_heal"])
            out.append(f"{mon.name} restored {healed} HP.")
        if item.get("cures_status") and mon.status:
            out.append(f"{mon.name} was cured of its {STATUS_TAGS[mon.status]}.")
            mon.status = None
            mon.confusion = 0
        if len(out) == 1:
            out.append("It had no effect.")
        return out

    def _throw_ball(self, idx: int, key: str, item: dict) -> List[str]:
        side = self.sides[idx]
        target = self.sides[1 - idx].active
        shakes, caught = catch_attempt(target.individual.species.catch_rate, target.hp, target.max_hp,
                                       target.status, float(item.get("catch_rate", 1.0)))
        ball_name = item.get("name", key)
        out = [f"{side.name} threw {'an' if ball_name[0].lower() in 'aeiou' else 'a'} {ball_name}!"]
        if caught:
            out.append(f"{'...' * 3} Gotcha! {target.individual.species.name} was caught!")
            self.finished = True
            self.winner = idx
            self.caught = target.individual
            self.caught_ball = key
            return out
        lines = {
            0: "Oh no! The Pokémon broke free!",
            1: "Aww! It appeared to be caught!",
            2: "Aargh! Almost had it!",
            3: "Gah! It was so close, too!",
        }
        out.append("..." * shakes + " " + lines[min(3, shakes)])
        return out

    # ------------------------------------------------------------ move usage
    def _use_move(self, idx: int, move_id: Optional[str], z: bool = False) -> List[str]:
        out: List[str] = []
        user = self.sides[idx].active
        foe_side = self.sides[1 - idx]
        foe = foe_side.active

        if move_id == "__recharge__" or user.must_recharge:
            user.must_recharge = False
            return [f"{user.name} must recharge!"]

        # Can the Pokémon act at all?
        if user.status == "slp":
            user.sleep_turns -= 1
            if user.sleep_turns > 0:
                return [f"{user.name} is fast asleep."]
            user.status = None
            out.append(f"{user.name} woke up!")
        move = dex.get_move(move_id) if move_id else None
        if move is None:
            move = dex.get_move("struggle")
        if (user.choice_lock and user.held in CHOICE_ITEMS and move["id"] != user.choice_lock
                and user.charging is None and user.pp.get(user.choice_lock, 0) > 0):
            move = dex.get_move(user.choice_lock)  # locked in by its Choice item
        if user.held == "assaultvest" and move["category"] == "Status":
            return out + [f"{user.name} can't use status moves while holding an Assault Vest!"]
        if user.status == "frz":
            if random.random() < 0.2 or (move.get("flags") and "defrost" in move["flags"]):
                user.status = None
                out.append(f"{user.name} thawed out!")
            else:
                return out + [f"{user.name} is frozen solid!"]
        if user.flinch:
            user.flinch = False
            user.charging = None
            return out + [f"{user.name} flinched and couldn't move!"]
        if user.confusion:
            user.confusion -= 1
            if user.confusion == 0:
                out.append(f"{user.name} snapped out of its confusion!")
            else:
                out.append(f"{user.name} is confused!")
                if random.random() < 1 / 3:
                    dmg = self._confusion_damage(user)
                    user.damage(dmg)
                    user.charging = None
                    return out + [f"It hurt itself in its confusion! (-{dmg} HP)"]
        if user.status == "par" and random.random() < 0.25:
            user.charging = None
            return out + [f"{user.name} is paralyzed! It can't move!"]

        # PP / Struggle
        charging_turn_two = user.charging == move["id"]
        if move["id"] != "struggle" and not charging_turn_two:
            if user.pp.get(move["id"], 0) <= 0:
                if not user.has_pp():
                    move = dex.get_move("struggle")
                else:
                    return out + [f"{user.name} has no PP left for {move['name']}!"]
            else:
                user.pp[move["id"]] -= 1
            if user.held in CHOICE_ITEMS and not user.choice_lock and move["id"] != "struggle":
                user.choice_lock = move["id"]

        # Z-Move
        if (z and "z" not in self.sides[idx].gimmicks_used and user.gimmick is None
                and move["category"] != "Status" and move["type"] == user.z_type()):
            self.sides[idx].gimmicks_used.add("z")
            user.gimmick = "z"
            out.append(f"💠 {user.name} surrounds itself with its Z-Power!")
            move = z_move(move)

        # Two-turn moves
        flags = move.get("flags", [])
        if "charge" in flags and not charging_turn_two:
            if not (move["id"] in ("solarbeam", "solarblade") and self.weather == "sun"):
                user.charging = move["id"]
                return out + [f"{user.name} used {move['name']}!", f"{user.name} is charging up!"]
        user.charging = None

        out.append(f"{user.name} used **{move['name']}**!")
        targets_self = move.get("target") in SELF_TARGETS

        # Protect-style moves
        if move.get("stallingMove"):
            chance = 1 / (3 ** user.protect_streak)
            if random.random() < chance:
                user.protect = True
                user.protect_streak += 1
                return out + [f"{user.name} protected itself!"]
            user.protect_streak = 0
            return out + ["But it failed!"]
        user.protect_streak = 0

        if move["id"] in WEATHER_MOVES:
            weather = WEATHER_MOVES[move["id"]]
            if self.weather == weather:
                return out + ["But it failed!"]
            self.weather, self.weather_turns = weather, 5
            return out + [WEATHER_TEXT[weather][0]]

        if not targets_self:
            if foe.fainted:
                return out + ["But there was no target..."]
            if foe.protect and move.get("isZ"):
                move = dict(move, zprotect=True)
                out.append(f"{foe.name} couldn't fully protect itself!")
            elif foe.protect and "protect" in flags:
                return out + [f"{foe.name} protected itself!"]
            if not self._accuracy_check(user, foe, move):
                return out + [f"{foe.name} avoided the attack!" if move["category"] != "Status" else "But it missed!"]

        if move["category"] == "Status":
            out.extend(self._status_move(user, foe, move, targets_self))
        else:
            out.extend(self._damaging_move(idx, user, foe, move))
        return out

    def _accuracy_check(self, user: BattleMon, foe: BattleMon, move: dict) -> bool:
        if "No Guard" in (user.ability, foe.ability):
            return True
        acc = move.get("accuracy", True)
        if move.get("ohko"):
            if foe.level > user.level:
                return False
            return random.random() * 100 < (30 + user.level - foe.level)
        if acc is True:
            return True
        if move["id"] == "toxic" and "Poison" in user.types:
            return True
        if move["id"] in ("thunder", "hurricane") and self.weather == "rain":
            return True
        if move["id"] == "blizzard" and self.weather == "snow":
            return True
        stage = user.boosts["accuracy"] - foe.boosts["evasion"]
        if user.ability == "Keen Eye" or move["id"] in ("chipaway", "sacredsword", "darkestlariat"):
            stage = user.boosts["accuracy"] - min(0, foe.boosts["evasion"])
        chance = acc * accuracy_multiplier(stage)
        if user.ability == "Compound Eyes":
            chance *= 1.3
        if user.ability == "Hustle" and move["category"] == "Physical":
            chance *= 0.8
        if foe.held == "brightpowder":
            chance *= 0.9
        return random.random() * 100 < chance

    def _effectiveness(self, move: dict, foe: BattleMon) -> float:
        return dex.type_effectiveness(move["type"], foe.types)

    def _ability_absorbs(self, foe: BattleMon, move_type: str) -> bool:
        entry = ABSORB_ABILITIES.get(foe.ability)
        return bool(entry and entry[0] == move_type)

    def _confusion_damage(self, mon: BattleMon) -> int:
        atk = mon.stats["atk"] * stage_multiplier(mon.boosts["atk"])
        dfn = mon.stats["def"] * stage_multiplier(mon.boosts["def"])
        base = math.floor(math.floor(math.floor(2 * mon.level / 5 + 2) * 40 * atk / max(1, dfn)) / 50) + 2
        return max(1, int(base * random.randint(85, 100) / 100))

    def _damaging_move(self, idx: int, user: BattleMon, foe: BattleMon, move: dict) -> List[str]:
        out: List[str] = []
        flags = move.get("flags", [])
        eff = self._effectiveness(move, foe)
        if move["id"] == "struggle":
            eff = 1.0
        if move.get("ohko") == "Ice" and "Ice" in foe.types:
            eff = 0
        if move["type"] == "Ground" and foe.held == "airballoon" and move["id"] != "thousandarrows":
            eff = 0
        if eff == 0:
            return [f"It doesn't affect {foe.name}..."]
        if self._ability_absorbs(foe, move["type"]) and move["id"] != "struggle":
            return self._absorb(foe, move)
        if foe.ability == "Wonder Guard" and eff <= 1 and move["id"] != "struggle":
            return [f"{foe.name}'s Wonder Guard protects it!"]
        if foe.ability in ("Soundproof",) and "sound" in flags:
            return [f"{foe.name}'s Soundproof blocks the move!"]
        if foe.ability == "Bulletproof" and "bullet" in flags:
            return [f"{foe.name}'s Bulletproof blocks the move!"]

        if not (move.get("basePower") or move.get("damage") or move.get("ohko")
                or move["id"] in HALF_HP_DAMAGE or move["id"] in VARIABLE_POWER):
            return ["But it failed! (This move's effect isn't simulated.)"]

        hits = 1
        multihit = move.get("multihit")
        if isinstance(multihit, list):
            lo, hi = multihit
            if user.ability == "Skill Link":
                hits = hi
            elif (lo, hi) == (2, 5):
                hits = random.choices([2, 3, 4, 5], weights=[35, 35, 15, 15])[0]
            else:
                hits = random.randint(lo, hi)
        elif isinstance(multihit, int):
            hits = multihit

        total = 0
        landed = 0
        crit_any = False
        for _ in range(hits):
            if foe.fainted:
                break
            dmg, crit = self._calc_damage(user, foe, move, eff)
            if foe.ability == "Sturdy" and foe.hp == foe.max_hp and dmg >= foe.hp:
                dmg = foe.hp - 1
                out.append(f"{foe.name} endured the hit with Sturdy!")
            elif foe.held == "focussash" and foe.hp == foe.max_hp and dmg >= foe.hp and foe.max_hp > 1:
                dmg = foe.hp - 1
                foe.consume_item()
                out.append(f"{foe.name} hung on using its Focus Sash!")
            dealt = foe.damage(dmg)
            if dealt and foe.held == "airballoon":
                foe.consume_item()
                out.append(f"{foe.name}'s Air Balloon popped!")
            total += dealt
            landed += 1
            crit_any = crit_any or crit
            if crit:
                out.append("A critical hit!")
            # Contact abilities
            if "contact" in flags and not user.fainted:
                out.extend(self._contact_effects(user, foe))
        if move.get("ohko"):
            out.append("It's a one-hit KO!")
        elif not (move.get("damage") or move["id"] in HALF_HP_DAMAGE):
            if eff > 1:
                out.append("It's super effective!")
            elif 0 < eff < 1:
                out.append("It's not very effective...")
        if hits > 1:
            out.append(f"Hit {landed} time(s)!")
        out.append(f"{foe.name} lost {total} HP ({foe.hp}/{foe.max_hp}).")

        # Drain / recoil
        if move.get("drain") and total:
            n, d = move["drain"]
            healed = user.heal(max(1, round(total * n / d)))
            if healed:
                out.append(f"{foe.name} had its energy drained! (+{healed} HP)")
        if move.get("recoil") and total and user.ability not in ("Rock Head", "Magic Guard"):
            n, d = move["recoil"]
            recoil = user.damage(max(1, round(total * n / d)))
            out.append(f"{user.name} is damaged by recoil! (-{recoil} HP)")
        if move.get("struggleRecoil"):
            recoil = user.damage(max(1, round(user.max_hp / 4)))
            out.append(f"{user.name} is damaged by recoil! (-{recoil} HP)")
        if move.get("mindBlownRecoil") and user.ability != "Magic Guard":
            recoil = user.damage(max(1, round(user.max_hp / 2)))
            out.append(f"{user.name} cut its own HP! (-{recoil} HP)")
        if move.get("selfdestruct") == "always":
            user.hp = 0
        if total and not user.fainted:
            out.extend(self._after_hit_items(user, foe, move, total))

        # Secondary effects
        if not foe.fainted and total and foe.ability != "Shield Dust":
            for sec in move.get("secondaries") or []:
                chance = sec.get("chance", 100) * (2 if user.ability == "Serene Grace" else 1)
                if random.random() * 100 >= chance:
                    continue
                if sec.get("status"):
                    out.extend(self._try_status(foe, sec["status"], move, quiet=True))
                if sec.get("volatileStatus") == "flinch" and foe.ability != "Inner Focus":
                    foe.flinch = True
                if sec.get("volatileStatus") == "confusion":
                    out.extend(self._confuse(foe, quiet=True))
                if sec.get("boosts"):
                    out.extend(self._apply_boosts(foe, sec["boosts"], source=user))
                if sec.get("self", {}).get("boosts"):
                    out.extend(self._apply_boosts(user, sec["self"]["boosts"]))
        if (total and not foe.fainted and user.held in FLINCH_ITEMS and not foe.flinch
                and foe.ability != "Inner Focus" and random.random() < 0.1):
            foe.flinch = True
        self_effect = move.get("self") or {}
        if total and self_effect.get("boosts"):
            out.extend(self._apply_boosts(user, self_effect["boosts"]))
        if total and self_effect.get("volatileStatus") == "mustrecharge":
            user.must_recharge = True
        if move.get("thawsTarget") and foe.status == "frz":
            foe.status = None
            out.append(f"{foe.name} thawed out!")
        if foe.fainted and user.ability in ("Moxie", "Chilling Neigh", "Grim Neigh"):
            stat = "spa" if user.ability == "Grim Neigh" else "atk"
            out.extend(self._apply_boosts(user, {stat: 1}))
        return out

    def _absorb(self, foe: BattleMon, move: dict) -> List[str]:
        _, effect = ABSORB_ABILITIES[foe.ability]
        if effect == "heal":
            healed = foe.heal(foe.max_hp // 4)
            return [f"{foe.name}'s {foe.ability} restored {healed} HP!" if healed else f"{foe.name}'s {foe.ability} made the move useless!"]
        if effect in ("atk", "spa", "spe", "def"):
            return [f"{foe.name}'s {foe.ability} absorbed the attack!"] + self._apply_boosts(foe, {effect: 1 if effect != "def" else 2})
        if foe.ability == "Flash Fire":
            foe.flash_fire = True
            return [f"{foe.name}'s Flash Fire powered up its Fire-type moves!"]
        return [f"It doesn't affect {foe.name}... ({foe.ability})"]

    def _contact_effects(self, user: BattleMon, foe: BattleMon) -> List[str]:
        out = []
        status = CONTACT_STATUS_ABILITIES.get(foe.ability)
        if status and random.random() < 0.3:
            res = self._try_status(user, status, None, quiet=True)
            if res:
                out.append(f"[{foe.name}'s {foe.ability}]")
                out.extend(res)
        if foe.ability in ("Rough Skin", "Iron Barbs") and user.ability != "Magic Guard":
            dmg = user.damage(max(1, user.max_hp // 8))
            out.append(f"{user.name} was hurt by {foe.name}'s {foe.ability}! (-{dmg} HP)")
        if foe.held == "rockyhelmet" and user.ability != "Magic Guard" and not user.fainted:
            dmg = user.damage(max(1, user.max_hp // 6))
            out.append(f"{user.name} was hurt by {foe.name}'s Rocky Helmet! (-{dmg} HP)")
        return out

    def _calc_damage(self, user: BattleMon, foe: BattleMon, move: dict, eff: float) -> Tuple[int, bool]:
        # Fixed damage moves
        if move.get("damage") == "level":
            return user.level, False
        if isinstance(move.get("damage"), int):
            return move["damage"], False
        if move["id"] in HALF_HP_DAMAGE:
            return max(1, foe.hp // 2), False
        if move.get("ohko"):
            return foe.hp, False

        power = move.get("basePower") or 0
        power = self._variable_power(user, foe, move, power)
        if power <= 0:
            return 0, False
        if (user.terastallized and move["type"] == user.tera_type and power < 60
                and not move.get("multihit") and move.get("priority", 0) <= 0):
            power = 60
        flags = move.get("flags", [])
        if user.ability == "Technician" and power <= 60:
            power *= 1.5
        if user.ability == "Iron Fist" and "punch" in flags:
            power *= 1.2
        if user.ability == "Strong Jaw" and "bite" in flags:
            power *= 1.5
        if user.ability == "Tough Claws" and "contact" in flags:
            power *= 1.3
        if user.ability == "Mega Launcher" and "pulse" in flags:
            power *= 1.5
        if user.ability == "Sharpness" and "slicing" in flags:
            power *= 1.5
        if user.ability == "Reckless" and (move.get("recoil") or move["id"] in ("jumpkick", "highjumpkick")):
            power *= 1.2
        if user.hp * 3 <= user.max_hp and PINCH_ABILITIES.get(user.ability) == move["type"]:
            power *= 1.5
        if user.flash_fire and move["type"] == "Fire":
            power *= 1.5
        item = user.held
        if item and TYPE_BOOST_ITEMS.get(item) == move["type"]:
            power *= 1.2
        if item == "muscleband" and move["category"] == "Physical":
            power *= 1.1
        if item == "wiseglasses" and move["category"] == "Special":
            power *= 1.1
        if move["id"] == "knockoff" and self._removable_item(foe):
            power *= 1.5

        # Critical hit
        crit_stage = ((move.get("critRatio", 1) - 1) + (2 if user.focus_energy else 0)
                      + (1 if user.ability == "Super Luck" else 0) + (1 if user.held in CRIT_ITEMS else 0))
        crit = bool(move.get("willCrit")) or random.random() < [1 / 24, 1 / 8, 1 / 2, 1, 1][min(4, max(0, crit_stage))]
        if foe.ability in ("Battle Armor", "Shell Armor"):
            crit = False

        physical = move["category"] == "Physical"
        if move["id"] in ("psyshock", "psystrike", "secretsword"):
            atk_key, def_key = "spa", "def"
        elif move["id"] == "bodypress":
            atk_key, def_key = "def", "def"
        else:
            atk_key, def_key = ("atk", "def") if physical else ("spa", "spd")
        attacker = foe if move["id"] == "foulplay" else user
        atk_stage = attacker.boosts[atk_key]
        def_stage = foe.boosts[def_key]
        if crit:
            atk_stage = max(0, atk_stage)
            def_stage = min(0, def_stage)
        if user.ability == "Unaware":
            def_stage = 0
        if foe.ability == "Unaware":
            atk_stage = 0
        atk = attacker.stats[atk_key] * stage_multiplier(atk_stage)
        dfn = foe.stats[def_key] * stage_multiplier(def_stage)

        if user.ability in ("Huge Power", "Pure Power") and atk_key == "atk":
            atk *= 2
        if user.ability == "Guts" and user.status and physical:
            atk *= 1.5
        if user.ability == "Hustle" and physical:
            atk *= 1.5
        if user.ability == "Solar Power" and self.weather == "sun" and not physical:
            atk *= 1.5
        if foe.ability == "Thick Fat" and move["type"] in ("Fire", "Ice"):
            atk *= 0.5
        if foe.ability == "Heatproof" and move["type"] == "Fire":
            atk *= 0.5
        if foe.ability == "Water Bubble" and move["type"] == "Fire":
            atk *= 0.5
        if foe.ability == "Marvel Scale" and foe.status and def_key == "def":
            dfn *= 1.5
        if foe.ability == "Fur Coat" and def_key == "def":
            dfn *= 2
        if user.held == "choiceband" and atk_key == "atk" and attacker is user:
            atk *= 1.5
        if user.held == "choicespecs" and atk_key == "spa" and attacker is user:
            atk *= 1.5
        if foe.held == "assaultvest" and def_key == "spd":
            dfn *= 1.5
        if foe.held == "eviolite" and foe.individual.species.data.get("evos"):
            dfn *= 1.5
        if self.weather == "sand" and "Rock" in foe.types and def_key == "spd":
            dfn *= 1.5
        if self.weather == "snow" and "Ice" in foe.types and def_key == "def":
            dfn *= 1.5

        base = math.floor(math.floor(math.floor(2 * user.level / 5 + 2) * power * atk / max(1, dfn)) / 50) + 2
        dmg = base
        if self.weather == "sun":
            dmg *= 1.5 if move["type"] == "Fire" else 0.5 if move["type"] == "Water" else 1
        elif self.weather == "rain":
            dmg *= 1.5 if move["type"] == "Water" else 0.5 if move["type"] == "Fire" else 1
        if crit:
            dmg *= 2.25 if user.ability == "Sniper" else 1.5
        dmg = math.floor(dmg * random.randint(85, 100) / 100)
        dmg = math.floor(dmg * self.stab(user, move["type"]))
        dmg = math.floor(dmg * eff)
        if user.status == "brn" and physical and user.ability != "Guts" and move["id"] != "facade":
            dmg = math.floor(dmg * 0.5)
        if foe.ability in ("Multiscale", "Shadow Shield") and foe.hp == foe.max_hp:
            dmg = math.floor(dmg * 0.5)
        if foe.ability in ("Filter", "Solid Rock", "Prism Armor") and eff > 1:
            dmg = math.floor(dmg * 0.75)
        if user.ability == "Tinted Lens" and eff < 1:
            dmg *= 2
        if foe.ability == "Fluffy" and "contact" in move.get("flags", []):
            dmg = math.floor(dmg * 0.5)
        if foe.ability == "Ice Scales" and not physical:
            dmg = math.floor(dmg * 0.5)
        if user.held == "expertbelt" and eff > 1:
            dmg = math.floor(dmg * 1.2)
        if user.held == "lifeorb":
            dmg = math.floor(dmg * 1.3)
        if move.get("zprotect"):
            dmg = math.floor(dmg / 4)
        return max(1, int(dmg)), crit

    def _variable_power(self, user: BattleMon, foe: BattleMon, move: dict, power: float) -> float:
        mid = move["id"]
        if mid == "facade" and user.status:
            return power * 2
        if mid in ("hex",) and foe.status:
            return power * 2
        if mid == "venoshock" and foe.status in ("psn", "tox"):
            return power * 2
        if mid in ("eruption", "waterspout", "dragonenergy"):
            return max(1, 150 * user.hp // user.max_hp)
        if mid in ("flail", "reversal"):
            ratio = 48 * user.hp // user.max_hp
            for limit, bp in ((1, 200), (4, 150), (9, 100), (16, 80), (32, 40)):
                if ratio <= limit:
                    return bp
            return 20
        if mid in ("lowkick", "grassknot"):
            w = foe.species.data.get("weightkg", 10)
            for limit, bp in ((200, 120), (100, 100), (50, 80), (25, 60), (10, 40)):
                if w >= limit:
                    return bp
            return 20
        if mid in ("heavyslam", "heatcrash"):
            ratio = user.species.data.get("weightkg", 1) / max(0.1, foe.species.data.get("weightkg", 1))
            for limit, bp in ((5, 120), (4, 100), (3, 80), (2, 60)):
                if ratio >= limit:
                    return bp
            return 40
        if mid in ("gyroball",):
            return min(150, 25 * self.effective_speed(foe) / max(1, self.effective_speed(user)) + 1)
        if mid == "electroball":
            ratio = self.effective_speed(user) / max(1, self.effective_speed(foe))
            for limit, bp in ((4, 150), (3, 120), (2, 80), (1, 60)):
                if ratio >= limit:
                    return bp
            return 40
        if mid in ("return", "frustration"):
            f = user.individual.friendship
            return max(1, (f if mid == "return" else 255 - f) * 10 // 25)
        if mid in ("storedpower", "powertrip"):
            return 20 + 20 * sum(max(0, v) for v in user.boosts.values())
        if mid == "acrobatics":
            return power * 2 if not user.item else power
        if mid == "weatherball" and self.weather:
            return power * 2
        if mid in ("solarbeam", "solarblade") and self.weather in ("rain", "sand", "snow"):
            return power / 2
        return power

    # ------------------------------------------------------ status & boosts
    def _can_status(self, mon: BattleMon, status: str, move: Optional[dict]) -> Tuple[bool, str]:
        if mon.fainted:
            return False, ""
        if mon.status:
            return False, f"{mon.name} is already {STATUS_NAMES.get(mon.status, mon.status)}!"
        if mon.ability in STATUS_IMMUNE_ABILITIES.get(status, set()):
            return False, f"{mon.name}'s {mon.ability} prevents it!"
        types = set(mon.types)
        if status == "brn" and "Fire" in types:
            return False, f"It doesn't affect {mon.name}..."
        if status == "par" and "Electric" in types:
            return False, f"It doesn't affect {mon.name}..."
        if status in ("psn", "tox") and types & {"Poison", "Steel"}:
            return False, f"It doesn't affect {mon.name}..."
        if status == "frz" and ("Ice" in types or self.weather == "sun"):
            return False, ""
        if move and move.get("category") == "Status":
            if move["id"] == "thunderwave" and "Ground" in types:
                return False, f"It doesn't affect {mon.name}..."
            if "powder" in move.get("flags", []) and ("Grass" in types or mon.ability == "Overcoat"):
                return False, f"It doesn't affect {mon.name}..."
        return True, ""

    def _try_status(self, mon: BattleMon, status: str, move: Optional[dict], quiet: bool = False) -> List[str]:
        ok, reason = self._can_status(mon, status, move)
        if not ok:
            return [] if quiet or not reason else [reason]
        mon.status = status
        if status == "slp":
            mon.sleep_turns = random.randint(2, 4)  # 1-3 turns asleep
        if status == "tox":
            mon.toxic_counter = 1
        verb = {"brn": "was burned", "par": "is paralyzed! It may be unable to move", "psn": "was poisoned",
                "tox": "was badly poisoned", "slp": "fell asleep", "frz": "was frozen solid"}[status]
        return [f"{mon.name} {verb}!"]

    def _confuse(self, mon: BattleMon, quiet: bool = False) -> List[str]:
        if mon.confusion or mon.fainted:
            return [] if quiet else [f"{mon.name} is already confused!"]
        if mon.ability == "Own Tempo":
            return [] if quiet else [f"{mon.name}'s Own Tempo prevents confusion!"]
        mon.confusion = random.randint(2, 5)
        return [f"{mon.name} became confused!"]

    def _apply_boosts(self, mon: BattleMon, boosts: Dict[str, int], source: Optional[BattleMon] = None) -> List[str]:
        out = []
        if mon.fainted:
            return out
        for stat, amount in boosts.items():
            if stat not in mon.boosts:
                continue
            if mon.ability == "Simple":
                amount *= 2
            if mon.ability == "Contrary":
                amount = -amount
            if amount < 0 and source is not None and source is not mon:
                if mon.ability in ("Clear Body", "White Smoke", "Full Metal Body"):
                    out.append(f"{mon.name}'s {mon.ability} prevents its stats from being lowered!")
                    continue
                if stat == "accuracy" and mon.ability == "Keen Eye":
                    continue
                if stat == "atk" and mon.ability == "Hyper Cutter":
                    continue
            before = mon.boosts[stat]
            mon.boosts[stat] = max(-6, min(6, before + amount))
            change = mon.boosts[stat] - before
            name = BOOST_NAMES[stat]
            if change == 0:
                out.append(f"{mon.name}'s {name} won't go any {'higher' if amount > 0 else 'lower'}!")
            else:
                word = {1: "rose", 2: "rose sharply", -1: "fell", -2: "harshly fell"}.get(change, "rose drastically" if change > 0 else "severely fell")
                out.append(f"{mon.name}'s {name} {word}!")
            if amount < 0 and change < 0 and source is not None and source is not mon:
                if mon.ability == "Defiant":
                    out.extend(self._apply_boosts(mon, {"atk": 2}))
                elif mon.ability == "Competitive":
                    out.extend(self._apply_boosts(mon, {"spa": 2}))
        return out

    def _status_move(self, user: BattleMon, foe: BattleMon, move: dict, targets_self: bool) -> List[str]:
        out: List[str] = []
        mid = move["id"]
        target = user if targets_self else foe
        did_something = False

        if mid == "rest":
            if user.hp == user.max_hp or user.ability in STATUS_IMMUNE_ABILITIES["slp"]:
                return ["But it failed!"]
            user.status = "slp"
            user.sleep_turns = 3
            user.hp = user.max_hp
            return [f"{user.name} slept and became healthy!"]
        if mid in ("haze",):
            for side in self.sides:
                side.active.boosts = {s: 0 for s in BOOST_STATS}
            return ["All stat changes were eliminated!"]
        if mid in ("painsplit",):
            avg = (user.hp + foe.hp) // 2
            user.hp, foe.hp = min(user.max_hp, avg), min(foe.max_hp, avg)
            return ["The battlers shared their pain!"]
        if mid in ("trick", "switcheroo"):
            if ((not user.item and not foe.item) or foe.ability in UNREMOVABLE_ABILITIES
                    or _fixed_item(user.item) or _fixed_item(foe.item)):
                return ["But it failed!"]
            user.item, foe.item = foe.item, user.item
            user.choice_lock = None
            foe.choice_lock = None
            out = [f"{user.name} switched items with its target!"]
            if user.item:
                out.append(f"{user.name} obtained {self._item_name(user.item)}.")
            if foe.item:
                out.append(f"{foe.name} obtained {self._item_name(foe.item)}.")
            return out
        if mid == "bellydrum":
            if user.hp <= user.max_hp // 2 or user.boosts["atk"] >= 6:
                return ["But it failed!"]
            user.damage(user.max_hp // 2)
            user.boosts["atk"] = 6
            return [f"{user.name} cut its own HP and maximized its Attack!"]

        if move.get("status"):
            res = self._try_status(target, move["status"], move)
            out.extend(res)
            did_something = did_something or bool(res)
        if move.get("boosts"):
            if not targets_self and foe.ability == "Magic Bounce":
                return [f"{foe.name} bounced the move back!"]
            out.extend(self._apply_boosts(target, move["boosts"], source=user))
            did_something = True
        if move.get("self", {}).get("boosts"):
            out.extend(self._apply_boosts(user, move["self"]["boosts"]))
            did_something = True
        vol = move.get("volatileStatus")
        if vol == "confusion":
            out.extend(self._confuse(target))
            did_something = True
        elif vol == "leechseed":
            if "Grass" in foe.types or foe.leech_seed:
                out.append(f"It doesn't affect {foe.name}...")
            else:
                foe.leech_seed = True
                out.append(f"{foe.name} was seeded!")
            did_something = True
        elif vol == "focusenergy":
            user.focus_energy = True
            out.append(f"{user.name} is getting pumped!")
            did_something = True
        heal = move.get("heal")
        if heal or mid in HALF_HEAL_MOVES:
            if user.hp == user.max_hp:
                out.append(f"{user.name}'s HP is full!")
            else:
                n, d = heal if heal else (1, 2)
                if mid in ("synthesis", "moonlight", "morningsun"):
                    n, d = (2, 3) if self.weather == "sun" else (1, 4) if self.weather else (1, 2)
                healed = user.heal(round(user.max_hp * n / d))
                out.append(f"{user.name} restored {healed} HP!")
            did_something = True
        if not did_something:
            out.append("But nothing happened! (This move's effect isn't simulated.)")
        return out

    # ---------------------------------------------------------- end of turn
    def _end_of_turn(self) -> List[str]:
        out: List[str] = []
        if self.weather:
            self.weather_turns -= 1
            if self.weather_turns <= 0:
                out.append(WEATHER_TEXT[self.weather][1])
                self.weather = None
            elif self.weather == "sand":
                for side in self.sides:
                    mon = side.active
                    if mon.fainted or set(mon.types) & {"Rock", "Ground", "Steel"}:
                        continue
                    if mon.ability in ("Sand Veil", "Sand Rush", "Sand Force", "Overcoat", "Magic Guard"):
                        continue
                    dmg = mon.damage(max(1, mon.max_hp // 16))
                    out.append(f"{mon.name} is buffeted by the sandstorm! (-{dmg} HP)")
        for idx in self._speed_order():
            mon = self.sides[idx].active
            foe = self.sides[1 - idx].active
            if mon.fainted:
                continue
            magic_guard = mon.ability == "Magic Guard"
            if mon.leech_seed and not foe.fainted and not magic_guard:
                dmg = mon.damage(max(1, mon.max_hp // 8))
                foe.heal(dmg)
                out.append(f"{mon.name}'s health is sapped by Leech Seed! (-{dmg} HP)")
            if mon.fainted:
                continue
            if mon.status == "brn" and not magic_guard:
                dmg = mon.damage(max(1, mon.max_hp // 16))
                out.append(f"{mon.name} was hurt by its burn! (-{dmg} HP)")
            elif mon.status == "psn" and not magic_guard:
                if mon.ability == "Poison Heal":
                    mon.heal(mon.max_hp // 8)
                else:
                    dmg = mon.damage(max(1, mon.max_hp // 8))
                    out.append(f"{mon.name} was hurt by poison! (-{dmg} HP)")
            elif mon.status == "tox" and not magic_guard:
                if mon.ability == "Poison Heal":
                    mon.heal(mon.max_hp // 8)
                else:
                    dmg = mon.damage(max(1, mon.max_hp * mon.toxic_counter // 16))
                    mon.toxic_counter = min(15, mon.toxic_counter + 1)
                    out.append(f"{mon.name} was hurt by poison! (-{dmg} HP)")
            if not mon.fainted and mon.ability == "Speed Boost":
                out.extend(self._apply_boosts(mon, {"spe": 1}))
            if not mon.fainted and mon.ability == "Rain Dish" and self.weather == "rain":
                mon.heal(mon.max_hp // 16)
            if not mon.fainted and mon.held == "leftovers" and mon.hp < mon.max_hp:
                healed = mon.heal(max(1, mon.max_hp // 16))
                out.append(f"{mon.name} restored a little HP using its Leftovers. (+{healed} HP)")
            elif not mon.fainted and mon.held == "blacksludge":
                if "Poison" in mon.types:
                    if mon.hp < mon.max_hp:
                        healed = mon.heal(max(1, mon.max_hp // 16))
                        out.append(f"{mon.name} restored a little HP using its Black Sludge. (+{healed} HP)")
                elif not magic_guard:
                    dmg = mon.damage(max(1, mon.max_hp // 8))
                    out.append(f"{mon.name} is hurt by its Black Sludge! (-{dmg} HP)")
        return out

    # ------------------------------------------------------------ held items
    def _item_name(self, key: Optional[str]) -> str:
        if not key:
            return "nothing"
        return (self.item_lookup(key) or {}).get("name", key)

    @staticmethod
    def _removable_item(mon: BattleMon) -> bool:
        return bool(mon.item) and mon.ability not in UNREMOVABLE_ABILITIES and not _fixed_item(mon.item)

    def _after_hit_items(self, user: BattleMon, foe: BattleMon, move: dict, total: int) -> List[str]:
        out: List[str] = []
        if move["id"] == "knockoff" and self._removable_item(foe) and not user.fainted:
            out.append(f"{user.name} knocked off {foe.name}'s {self._item_name(foe.item)}!")
            foe.item = None
            foe.choice_lock = None
        elif move["id"] in ("thief", "covet") and not user.item and self._removable_item(foe):
            out.append(f"{user.name} stole {foe.name}'s {self._item_name(foe.item)}!")
            user.item, foe.item = foe.item, None
            foe.choice_lock = None
        if user.held == "shellbell" and user.hp < user.max_hp:
            healed = user.heal(max(1, total // 8))
            if healed:
                out.append(f"{user.name} restored HP using its Shell Bell. (+{healed} HP)")
        if user.held == "lifeorb" and user.ability != "Magic Guard":
            lost = user.damage(max(1, user.max_hp // 10))
            out.append(f"{user.name} lost some of its HP to its Life Orb! (-{lost} HP)")
        return out

    def _all_item_triggers(self) -> List[str]:
        out: List[str] = []
        for side in self.sides:
            out.extend(self._item_triggers(side.active))
        return out

    def _item_triggers(self, mon: BattleMon) -> List[str]:
        """Berries and herbs that activate on their own."""
        item = mon.held
        if not item or mon.fainted:
            return []
        name = self._item_name(item)
        if item == "sitrusberry" and mon.hp <= mon.max_hp // 2:
            mon.consume_item()
            healed = mon.heal(max(1, mon.max_hp // 4))
            return [f"{mon.name} restored HP using its {name}! (+{healed} HP)"]
        if item == "oranberry" and mon.hp <= mon.max_hp // 2:
            mon.consume_item()
            healed = mon.heal(10)
            return [f"{mon.name} restored HP using its {name}! (+{healed} HP)"]
        if item in PINCH_BERRIES and mon.hp <= mon.max_hp // 4:
            mon.consume_item()
            return [f"{mon.name} ate its {name}!"] + self._apply_boosts(mon, {PINCH_BERRIES[item]: 1})
        if item == "lumberry" and (mon.status or mon.confusion):
            mon.consume_item()
            mon.status, mon.confusion = None, 0
            return [f"{mon.name}'s {name} cured its status!"]
        if item in STATUS_BERRIES and mon.status in STATUS_BERRIES[item]:
            mon.consume_item()
            mon.status = None
            return [f"{mon.name}'s {name} cured its status!"]
        if item == "persimberry" and mon.confusion:
            mon.consume_item()
            mon.confusion = 0
            return [f"{mon.name}'s {name} snapped it out of confusion!"]
        if item == "leppaberry":
            empty = [m for m, pp in mon.pp.items() if pp <= 0]
            if empty:
                mon.consume_item()
                mon.pp[empty[0]] = 10
                move = dex.get_move(empty[0])
                return [f"{mon.name} restored PP to {move['name'] if move else empty[0]} using its {name}!"]
        if item == "whiteherb" and any(v < 0 for v in mon.boosts.values()):
            mon.consume_item()
            for stat, value in mon.boosts.items():
                if value < 0:
                    mon.boosts[stat] = 0
            return [f"{mon.name} returned its stats to normal using its White Herb!"]
        return []

    def _check_faints(self, out: List[str]) -> None:
        for idx, side in enumerate(self.sides):
            mon = side.active
            if mon.fainted and not side.needs_switch:
                if not any(k[1] is mon for k in self.knockouts):
                    out.append(f"💥 {mon.name} fainted!")
                    self.knockouts.append((idx, mon))
                if side.alive():
                    side.needs_switch = True
        alive = [bool(s.alive()) for s in self.sides]
        if not all(alive) and not self.finished:
            self.finished = True
            if not any(alive):
                self.winner = None
            else:
                self.winner = alive.index(True)

    # ------------------------------------------------------------- rewards
    def experience_awards(self) -> Dict[int, List[Tuple[BattleMon, int, Dict[str, int]]]]:
        """side index -> [(mon, exp, ev_yield)] for every knocked-out opponent."""
        awards: Dict[int, List[Tuple[BattleMon, int, Dict[str, int]]]] = {0: [], 1: []}
        for fainted_side, fainted in self.knockouts:
            winner_side = 1 - fainted_side
            side = self.sides[winner_side]
            participants = [m for m in side.mons if fainted in m.faced and not m.fainted]
            for mon in participants:
                exp = classes.experience_yield(fainted.individual, mon.individual.level, trainer=self.battle_type == "trainer")
                awards[winner_side].append((mon, exp, dict(fainted.individual.species.data.get("ev_yield", {}))))
        return awards


def catch_attempt(catch_rate: int, hp: int, max_hp: int, status: Optional[str], ball_bonus: float) -> Tuple[int, bool]:
    """Gen 3/4 capture formula. Returns (number of shakes, caught?)."""
    status_bonus = 2.5 if status in ("slp", "frz") else 1.5 if status in ("par", "brn", "psn", "tox") else 1.0
    a = ((3 * max_hp - 2 * hp) * catch_rate * ball_bonus) / (3 * max_hp) * status_bonus
    if a >= 255:
        return 4, True
    b = 1048560 / math.sqrt(math.sqrt(16711680 / max(1, a)))
    shakes = 0
    for _ in range(4):
        if random.randint(0, 65535) < b:
            shakes += 1
        else:
            break
    return shakes, shakes == 4
