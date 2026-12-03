from __future__ import annotations

import math
import random
import time
import uuid
from functools import lru_cache
from typing import Dict, List, Optional, Sequence, Tuple

import dex

"""
Species and Individual Pokémon.

A Species is a read-only view of a Pokédex entry (data/species.json, generated
from Pokémon Showdown + PokeAPI). An Individual is one Pokémon in the wild or
in someone's collection, with its own level, IVs, EVs, nature, ability,
gender, shininess, friendship and moveset.
"""

# Keys used in saved user data (kept for backwards compatibility).
STAT_KEYS = ("hp", "attack", "defense", "sp_attack", "sp_defense", "speed")
# Saved key -> Showdown key
SD_KEY = {
    "hp": "hp",
    "attack": "atk",
    "defense": "def",
    "sp_attack": "spa",
    "sp_defense": "spd",
    "speed": "spe",
}

SHINY_ODDS = 4096
HIDDEN_ABILITY_ODDS = 50
MAX_FRIENDSHIP = 255
FRIENDSHIP_EVOLUTION = 160


class Species:
    """A Pokédex entry. Wraps a record from data/species.json."""

    def __init__(self, data: dict):
        self.data = data

    def __repr__(self) -> str:
        return f"Species({self.name!r})"

    def __eq__(self, other) -> bool:
        return isinstance(other, Species) and other.id == self.id

    def __hash__(self) -> int:
        return hash(self.id)

    # Basic info -----------------------------------------------------------
    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def pokedex_number(self) -> int:
        return int(self.data["num"])

    @property
    def name(self) -> str:
        return self.data["name"]

    @property
    def base_name(self) -> str:
        return self.data.get("baseSpecies") or self.name

    @property
    def forme(self) -> str:
        return self.data.get("forme", "")

    @property
    def types(self) -> List[str]:
        return list(self.data["types"])

    @property
    def base_stats(self) -> Dict[str, int]:
        return dict(self.data["baseStats"])

    @property
    def catch_rate(self) -> int:
        return int(self.data.get("catch_rate", 45))

    @property
    def growth_rate(self) -> str:
        return self.data.get("growth_rate", "medium-fast")

    @property
    def base_experience(self) -> int:
        return int(self.data.get("base_experience", 64))

    @property
    def base_friendship(self) -> int:
        return int(self.data.get("base_friendship", 50))

    @property
    def genus(self) -> str:
        return self.data.get("genus", "")

    @property
    def flavor(self) -> str:
        return self.data.get("flavor", "")

    @property
    def generation(self) -> int:
        return dex.generation_of(self.pokedex_number)

    @property
    def is_legendary(self) -> bool:
        return bool(self.data.get("legendary"))

    @property
    def is_mythical(self) -> bool:
        return bool(self.data.get("mythical"))

    @property
    def status(self) -> str:
        if self.is_mythical:
            return "Mythical"
        if self.is_legendary:
            return "Legendary"
        return "Normal"

    # Legacy accessors used across the bot --------------------------------
    @property
    def pokedex_species(self) -> str:
        return self.genus

    @property
    def hp(self) -> int:
        return self.data["baseStats"]["hp"]

    @property
    def attack(self) -> int:
        return self.data["baseStats"]["atk"]

    @property
    def defense(self) -> int:
        return self.data["baseStats"]["def"]

    @property
    def sp_attack(self) -> int:
        return self.data["baseStats"]["spa"]

    @property
    def sp_defense(self) -> int:
        return self.data["baseStats"]["spd"]

    @property
    def speed(self) -> int:
        return self.data["baseStats"]["spe"]

    def get_bst(self) -> int:
        return sum(self.data["baseStats"].values())

    def get_stats_list(self) -> List[int]:
        bs = self.data["baseStats"]
        return [bs[k] for k in dex.STAT_ORDER]

    def get_elemental_typing(self) -> List[str]:
        return self.types

    def get_abilities(self) -> List[str]:
        abilities = self.data.get("abilities", {})
        out = []
        for slot in ("0", "1", "S"):
            if abilities.get(slot):
                out.append(abilities[slot])
        if abilities.get("H"):
            out.append(f"{abilities['H']} (Hidden)")
        return out

    def regular_abilities(self) -> List[str]:
        abilities = self.data.get("abilities", {})
        return [abilities[s] for s in ("0", "1") if abilities.get(s)]

    def hidden_ability(self) -> Optional[str]:
        return self.data.get("abilities", {}).get("H")

    def naive_image(self, shiny: bool = False) -> str:
        return dex.sprite_url(self.data, shiny)

    def battle_sprite(self, shiny: bool = False, back: bool = False) -> str:
        return dex.animated_sprite_url(self.data, shiny, back)

    def learnset(self) -> dict:
        return dex.learnset(self.id)

    def can_learn(self, move_id: str) -> bool:
        ls = self.learnset()
        move_id = dex.to_id(move_id)
        return move_id in ls.get("other", []) or any(m == move_id for _, m in ls.get("levelup", []))

    def evolutions(self) -> List["Species"]:
        out = []
        for name in self.data.get("evos", []):
            s = Species.load_index(name)
            if s:
                out.append(s)
        return out

    def prevo(self) -> Optional["Species"]:
        return Species.load_index(self.data["prevo"]) if self.data.get("prevo") else None

    def evolution_method(self) -> str:
        """Human readable description of how this species is evolved into."""
        d = self.data
        etype = d.get("evoType")
        cond = f" ({d['evoCondition']})" if d.get("evoCondition") else ""
        if etype == "useItem":
            return f"Use {d.get('evoItem', 'an item')}{cond}"
        if etype == "trade":
            item = f" holding {d['evoItem']}" if d.get("evoItem") else ""
            return f"Trade{item}{cond}"
        if etype == "levelFriendship":
            return f"Level up with high friendship{cond}"
        if etype == "levelMove":
            return f"Level up knowing {d.get('evoMove', 'a move')}{cond}"
        if etype == "levelHold":
            return f"Level up holding {d.get('evoItem', 'an item')}{cond}"
        if etype in ("levelExtra", "other"):
            lvl = f"Lv. {d['evoLevel']} " if d.get("evoLevel") else ""
            condition = d.get("evoCondition", "Special condition")
            if condition[:1].islower():
                condition = "Level up " + condition
            return f"{lvl}{condition}".strip()
        if d.get("evoLevel"):
            return f"Lv. {d['evoLevel']}{cond}"
        return "Special"

    @classmethod
    def load_index(cls, key, file_path=None) -> Optional["Species"]:
        """Load a species by national dex number, Showdown id, or name."""
        return _species_cached(key if not isinstance(key, str) else dex.to_id(key))


@lru_cache(maxsize=None)
def _species_cached(key) -> Optional[Species]:
    data = dex.get_species(key)
    return Species(data) if data else None


# ---------------------------------------------------------------------------
# Experience
# ---------------------------------------------------------------------------

def _growth_experience(level: int, rate: str) -> int:
    """Total experience needed to reach `level` (main-series formulas)."""
    n = max(1, min(100, int(level)))
    if n == 1:
        return 0
    rate = (rate or "medium-fast").lower()
    if rate == "fast":
        return (4 * n ** 3) // 5
    if rate in ("medium-fast", "medium"):
        return n ** 3
    if rate == "slow":
        return (5 * n ** 3) // 4
    if rate == "medium-slow":
        return max(0, int((6 / 5) * n ** 3 - 15 * n ** 2 + 100 * n - 140))
    if rate in ("erratic", "slow-then-very-fast"):
        if n < 50:
            return (n ** 3 * (100 - n)) // 50
        if n < 68:
            return (n ** 3 * (150 - n)) // 100
        if n < 98:
            return (n ** 3 * ((1911 - 10 * n) // 3)) // 500
        return (n ** 3 * (160 - n)) // 100
    if rate in ("fluctuating", "fast-then-very-slow"):
        if n < 15:
            return (n ** 3 * ((n + 1) // 3 + 24)) // 50
        if n < 36:
            return (n ** 3 * (n + 14)) // 50
        return (n ** 3 * (n // 2 + 32)) // 50
    return n ** 3


def _experience_to_level(exp: int, rate: str) -> int:
    level = 1
    while level < 100 and _growth_experience(level + 1, rate) <= exp:
        level += 1
    return level


def experience_yield(defeated: "Individual", victor_level: int, trainer: bool = False) -> int:
    """Gen 5+ scaled experience formula."""
    b = defeated.species.base_experience
    lp = max(1, victor_level)
    ld = defeated.level
    a = 1.5 if trainer else 1.0
    exp = (b * ld / 5) * ((2 * ld + 10) / (ld + lp + 10)) ** 2.5 + 1
    return max(1, int(exp * a))


# ---------------------------------------------------------------------------
# Individuals
# ---------------------------------------------------------------------------

def _random_gender(species: Species) -> str:
    fixed = species.data.get("gender")
    if fixed in ("M", "F", "N"):
        return fixed
    ratio = species.data.get("genderRatio") or {"M": 0.5, "F": 0.5}
    return "M" if random.random() < ratio.get("M", 0.5) else "F"


class Individual:
    """One Pokémon in the wild or in a collection."""

    def __init__(
        self,
        species: Species,
        nickname: Optional[str] = None,
        level: int = 1,
        shiny: Optional[bool] = None,
        instance_id: Optional[str] = None,
        ivs: Optional[Dict[str, int]] = None,
        evs: Optional[Dict[str, int]] = None,
        experience: Optional[int] = None,
        moveset: Optional[Sequence[str]] = None,
        nature: Optional[str] = None,
        ability: Optional[str] = None,
        gender: Optional[str] = None,
        friendship: Optional[int] = None,
        caught_at: Optional[float] = None,
        ball: Optional[str] = None,
        held_item: Optional[str] = None,
        tera_type: Optional[str] = None,
    ):
        if species is None:
            raise ValueError("Individual requires a species")
        self.species = species
        self.nickname = nickname or None
        self.level = max(1, min(100, int(level)))
        self.shiny = bool(shiny) if shiny is not None else random.randint(1, SHINY_ODDS) == 1
        self.instance_id = instance_id or uuid.uuid4().hex
        self.ivs = self._normalise_ivs(ivs)
        self.evs = self._normalise_evs(evs)
        self.experience = self._normalise_experience(experience)
        self.nature = self._normalise_nature(nature)
        self.ability = self._normalise_ability(ability)
        self.gender = gender if gender in ("M", "F", "N") else _random_gender(species)
        self.friendship = int(friendship) if friendship is not None else species.base_friendship
        self.friendship = max(0, min(MAX_FRIENDSHIP, self.friendship))
        self.caught_at = caught_at
        self.ball = ball
        self.held_item = held_item or None
        # Tera Type: one of its own types unless changed with a Tera Shard (/teratype).
        self.tera_type = tera_type if tera_type in dex.TYPE_EMOJI else species.types[0]
        self.moves = self._normalise_moves(moveset)

    # Normalisation -------------------------------------------------------
    @staticmethod
    def _normalise_ivs(raw: Optional[Dict[str, int]]) -> Dict[str, int]:
        ivs: Dict[str, int] = {}
        raw = raw if isinstance(raw, dict) else {}
        for key in STAT_KEYS:
            value = raw.get(key)
            ivs[key] = random.randint(0, 31) if value is None else max(0, min(31, int(value)))
        return ivs

    @staticmethod
    def _normalise_evs(raw: Optional[Dict[str, int]]) -> Dict[str, int]:
        raw = raw if isinstance(raw, dict) else {}
        evs = {key: max(0, min(252, int(raw.get(key, 0) or 0))) for key in STAT_KEYS}
        total = sum(evs.values())
        if total > 510:
            factor = 510 / total
            for key in STAT_KEYS:
                evs[key] = int(math.floor(evs[key] * factor))
        return evs

    def _normalise_experience(self, exp: Optional[int]) -> int:
        rate = self.species.growth_rate
        low = _growth_experience(self.level, rate)
        high = _growth_experience(self.level + 1, rate) if self.level < 100 else low
        if isinstance(exp, (int, float)) and low <= exp < max(high, low + 1):
            return int(exp)
        # Stored level wins; reset exp to the floor of that level.
        return low

    @staticmethod
    def _normalise_nature(nature: Optional[str]) -> str:
        data = dex.get_nature(nature)
        if data:
            return data["name"]
        return random.choice([n["name"] for n in dex.natures_data().values()])

    def _normalise_ability(self, ability: Optional[str]) -> str:
        valid = set(self.species.regular_abilities())
        hidden = self.species.hidden_ability()
        if hidden:
            valid.add(hidden)
        special = self.species.data.get("abilities", {}).get("S")
        if special:
            valid.add(special)
        if ability in valid:
            return ability
        regular = self.species.regular_abilities() or [self.species.data["abilities"].get("0", "")]
        if hidden and random.randint(1, HIDDEN_ABILITY_ODDS) == 1:
            return hidden
        return random.choice(regular)

    def default_moves(self) -> List[str]:
        """The four most recent level-up moves, like a wild Pokémon in the games."""
        levelup = [mv for lvl, mv in self.species.learnset().get("levelup", []) if lvl <= self.level and dex.get_move(mv)]
        recent = list(dict.fromkeys(reversed(levelup)))  # most recent first, unique
        chosen = recent[:4]
        damaging = [mv for mv in recent if dex.get_move(mv)["category"] != "Status"]
        if damaging and not any(mv in damaging for mv in chosen):
            chosen = chosen[:3] + [damaging[0]]
        if not chosen:
            chosen = ["tackle"]
        return list(reversed(chosen))

    def _normalise_moves(self, moveset: Optional[Sequence[str]]) -> List[str]:
        available: List[str] = []
        for name in moveset or []:
            move_id = dex.to_id(name)
            if dex.get_move(move_id) and move_id not in available:
                available.append(move_id)
        if not available:
            available = self.default_moves()
        return available[:4]

    # Basic info ----------------------------------------------------------
    def get_name(self) -> str:
        return self.nickname or self.species.name

    def get_title(self) -> str:
        if not self.nickname or self.nickname == self.species.name:
            return self.species.name
        return f"{self.nickname} ({self.species.name})"

    def gender_symbol(self) -> str:
        return {"M": "♂", "F": "♀"}.get(self.gender, "")

    def display(self) -> str:
        """Short one-line description for lists."""
        shiny = " ✨" if self.shiny else ""
        return f"{self.get_title()} {self.gender_symbol()} Lv{self.level}{shiny}".replace("  ", " ")

    @property
    def types(self) -> List[str]:
        return self.species.types

    # Stats ---------------------------------------------------------------
    def total_evs(self) -> int:
        return sum(self.evs.values())

    def remaining_ev_capacity(self) -> int:
        return max(0, 510 - self.total_evs())

    def add_evs(self, ev_yield: Dict[str, int]) -> int:
        """Add an EV yield (Showdown stat keys), respecting the 252 / 510 caps."""
        reverse = {v: k for k, v in SD_KEY.items()}
        added = 0
        for sd_key, amount in (ev_yield or {}).items():
            key = reverse.get(sd_key, sd_key)
            if key not in self.evs:
                continue
            gain = max(0, min(int(amount), 252 - self.evs[key], self.remaining_ev_capacity()))
            self.evs[key] += gain
            added += gain
        return added

    def iv_total(self) -> int:
        return sum(self.ivs.values())

    def iv_percent(self) -> float:
        return self.iv_total() / 186 * 100

    def get_stats(self, level: Optional[int] = None) -> Dict[str, int]:
        """Real main-series stat formula including IVs, EVs and nature."""
        level = level or self.level
        stats: Dict[str, int] = {}
        for key in STAT_KEYS:
            sd = SD_KEY[key]
            base = self.species.base_stats[sd]
            core = (2 * base + self.ivs[key] + self.evs[key] // 4) * level // 100
            if sd == "hp":
                stats[key] = 1 if self.species.id == "shedinja" else core + level + 10
            else:
                stats[key] = int((core + 5) * dex.nature_multiplier(self.nature, sd))
        return stats

    def max_hp(self) -> int:
        return self.get_stats()["hp"]

    def get_stats_list(self) -> List[int]:
        stats = self.get_stats()
        return [stats[k] for k in STAT_KEYS]

    # Moves ---------------------------------------------------------------
    def get_move_names(self) -> List[str]:
        return [dex.get_move(m)["name"] for m in self.moves if dex.get_move(m)]

    def get_move_objects(self) -> List[dict]:
        return [dex.get_move(m) for m in self.moves if dex.get_move(m)]

    def learnable_now(self) -> List[str]:
        """Level-up moves this Pokémon could know at its current level."""
        return list(dict.fromkeys(mv for lvl, mv in self.species.learnset().get("levelup", []) if lvl <= self.level))

    # Experience / evolution ---------------------------------------------
    def exp_to_next_level(self) -> int:
        if self.level >= 100:
            return 0
        return _growth_experience(self.level + 1, self.species.growth_rate) - self.experience

    def gain_experience(self, amount: int) -> Dict[str, List[str]]:
        events: Dict[str, List[str]] = {"level": [], "evolution": [], "moves": []}
        amount = max(0, int(amount))
        if amount <= 0 or self.level >= 100:
            return events
        cap = _growth_experience(100, self.species.growth_rate)
        self.experience = min(cap, self.experience + amount)
        new_level = _experience_to_level(self.experience, self.species.growth_rate)
        if new_level > self.level:
            old_level = self.level
            self.level = new_level
            self.friendship = min(MAX_FRIENDSHIP, self.friendship + 2 * (new_level - old_level))
            events["level"].append(f"grew to Lv{new_level}!")
            self._learn_level_moves(old_level, new_level, events)
            evo = self.automatic_evolution()
            if evo:
                old_name = self.species.name
                self.evolve(evo)
                events["evolution"].append(f"{old_name} evolved into {evo.name}!")
                self._learn_level_moves(0, 0, events, evolved=True)
        return events

    def _learn_level_moves(self, old_level: int, new_level: int, events, evolved: bool = False) -> None:
        for lvl, mv in self.species.learnset().get("levelup", []):
            if evolved:
                # Evolution moves (level 0) plus anything learned at the current level.
                if lvl != 0 and lvl != self.level:
                    continue
            elif not (old_level < lvl <= new_level):
                continue
            if mv in self.moves or not dex.get_move(mv):
                continue
            name = dex.get_move(mv)["name"]
            if len(self.moves) < 4:
                self.moves.append(mv)
                events["moves"].append(f"learned {name}!")
            else:
                events["moves"].append(f"can learn {name} (use `/learn`).")

    def evolution_options(self, item: Optional[str] = None, traded: bool = False,
                          trade_partner: Optional[Species] = None) -> List[Tuple[Species, str, bool]]:
        """(target, method text, requirement met?) for every possible evolution.

        `item` is an item from the bag; the Pokémon's held item also counts for
        "level up holding" and "trade holding" evolutions. `traded` is True
        right after a trade (trade evolutions).
        """
        options = []
        item_id = dex.to_id(item) if item else None
        held_id = dex.to_id(self.held_item) if self.held_item else None
        for target in self.species.evolutions():
            d = target.data
            etype = d.get("evoType")
            ok = False
            if etype is None:
                ok = self.level >= int(d.get("evoLevel") or 1)
                gender_req = d.get("gender")
                if gender_req in ("M", "F") and self.species.data.get("gender") not in ("M", "F"):
                    ok = ok and self.gender == gender_req
            elif etype == "useItem":
                ok = item_id is not None and item_id == dex.to_id(d.get("evoItem", ""))
            elif etype == "levelFriendship":
                ok = self.friendship >= FRIENDSHIP_EVOLUTION
            elif etype == "trade":
                needed = dex.to_id(d["evoItem"]) if d.get("evoItem") else None
                if traded:
                    ok = needed is None or held_id == needed
                    partner = _trade_partner_requirement(d)
                    if partner and (trade_partner is None or dex.to_id(trade_partner.base_name) != partner):
                        ok = False
                else:
                    # Without a trade, a Linking Cord (or the item it needs) stands in for one.
                    ok = item_id == (needed or "linkingcord") or (needed is not None and held_id == needed
                                                                   and item_id == "linkingcord")
            elif etype == "levelMove":
                ok = dex.to_id(d.get("evoMove", "")) in self.moves
            elif etype == "levelHold":
                needed = dex.to_id(d.get("evoItem", ""))
                ok = needed in (item_id, held_id)
            elif etype in ("levelExtra", "other"):
                ok = self.level >= int(d.get("evoLevel") or 30)
            options.append((target, target.evolution_method(), ok))
        return options

    def trade_evolution(self, partner: Optional[Species] = None) -> Optional[Species]:
        """The species this Pokémon evolves into when traded, if any."""
        for target, _, ok in self.evolution_options(traded=True, trade_partner=partner):
            if ok and target.data.get("evoType") == "trade":
                return target
        return None

    def automatic_evolution(self) -> Optional[Species]:
        """Plain level-up evolutions happen automatically, as in the games."""
        eligible = [t for t, _, ok in self.evolution_options() if ok and t.data.get("evoType") is None]
        if not eligible:
            return None
        same_region = [t for t in eligible if t.forme == self.species.forme] or eligible
        return random.choice(same_region)

    def evolve(self, target: Species) -> None:
        """Change species, keeping the same ability slot (1, 2 or hidden)."""
        old_slots = {name: slot for slot, name in self.species.data.get("abilities", {}).items()}
        slot = old_slots.get(self.ability, "0")
        self.species = target
        new_abilities = target.data.get("abilities", {})
        self.ability = new_abilities.get(slot) or new_abilities.get("0", self.ability)

    # Serialisation -------------------------------------------------------
    @classmethod
    def from_dict(cls, data) -> Optional["Individual"]:
        if not data or "species" not in data:
            return None
        species = None
        if data.get("form"):
            species = Species.load_index(data["form"])
        if species is None:
            species = Species.load_index(data["species"])
        if species is None:
            return None
        raw_ivs = data.get("ivs")
        if isinstance(raw_ivs, list):
            raw_ivs = {key: raw_ivs[idx] for idx, key in enumerate(STAT_KEYS) if idx < len(raw_ivs)}
        raw_evs = data.get("evs")
        if isinstance(raw_evs, list):
            raw_evs = {key: raw_evs[idx] for idx, key in enumerate(STAT_KEYS) if idx < len(raw_evs)}
        return cls(
            species,
            nickname=data.get("nickname"),
            level=data.get("level", 1),
            shiny=data.get("shiny", False),
            instance_id=data.get("uid"),
            ivs=raw_ivs,
            evs=raw_evs,
            experience=data.get("experience"),
            moveset=data.get("moves"),
            nature=data.get("nature"),
            ability=data.get("ability"),
            gender=data.get("gender"),
            friendship=data.get("friendship"),
            caught_at=data.get("caught_at"),
            ball=data.get("ball"),
            held_item=data.get("item") or None,
            tera_type=data.get("tera"),
        )

    def to_dict(self) -> dict:
        data = {
            "nickname": self.nickname,
            "species": self.species.pokedex_number,
            "form": self.species.id if self.species.forme else None,
            "level": self.level,
            "shiny": self.shiny,
            "uid": self.instance_id,
            "item": self.held_item or "",
            "tera": self.tera_type,
            "ivs": {key: int(self.ivs[key]) for key in STAT_KEYS},
            "evs": {key: int(self.evs[key]) for key in STAT_KEYS},
            "experience": int(self.experience),
            "moves": list(self.moves),
            "nature": self.nature,
            "ability": self.ability,
            "gender": self.gender,
            "friendship": int(self.friendship),
            "caught_at": self.caught_at,
            "ball": self.ball,
        }
        return data

    def mark_caught(self, ball: str) -> None:
        self.ball = ball
        self.caught_at = time.time()


def _trade_partner_requirement(data: dict) -> Optional[str]:
    """Karrablast and Shelmet only evolve when traded for each other."""
    cond = (data.get("evoCondition") or "").lower()
    marker = "with a "
    if marker in cond:
        return dex.to_id(cond.split(marker, 1)[1])
    return None


def competitive_moveset(species: Species, level: int, rng: Optional[random.Random] = None) -> List[str]:
    """
    A sensible moveset for trainer-owned Pokémon (gym leaders etc.): strong
    same-type attacks, a coverage move and a useful status move, chosen from
    moves it could know by this level (level-up) or from TMs.
    """
    rng = rng or random
    ls = species.learnset()
    pool = {mv for lvl, mv in ls.get("levelup", []) if lvl <= level}
    if level >= 25:
        pool |= set(ls.get("other", []))
    stab_types = set(species.types)
    stats = species.base_stats
    physical = stats["atk"] >= stats["spa"]
    attacks, status = [], []
    for mv in pool:
        move = dex.get_move(mv)
        if not move or move.get("isZ") or move.get("isMax"):
            continue
        if move["category"] == "Status":
            status.append(move)
            continue
        power = move.get("basePower") or 0
        if power < 40 or move.get("flags", {}) and "charge" in move.get("flags", []):
            continue
        if move.get("self", {}).get("volatileStatus") == "mustrecharge" or mv in ("selfdestruct", "explosion",
                                                                                   "memento", "finalgambit"):
            continue
        # Cap raw power by level so early gyms don't open with Hyper Beam-tier moves.
        cap = 60 + level * 1.6
        acc = 100 if move.get("accuracy") is True else move.get("accuracy", 100)
        fits = (move["category"] == "Physical") == physical
        score = min(power, cap) * (acc / 100) * (1.5 if move["type"] in stab_types else 1.0) * (1.0 if fits else 0.75)
        attacks.append((score, move))
    attacks.sort(key=lambda e: e[0], reverse=True)
    chosen: List[str] = []
    covered = set()
    for _, move in attacks:  # best attack of each type first
        if move["type"] in covered:
            continue
        chosen.append(move["id"])
        covered.add(move["type"])
        if len(chosen) == 3:
            break
    useful_status = [m for m in status if m["id"] in GOOD_STATUS_MOVES]
    if useful_status:
        chosen.append(rng.choice(useful_status)["id"])
    for _, move in attacks:
        if len(chosen) >= 4:
            break
        if move["id"] not in chosen:
            chosen.append(move["id"])
    return chosen[:4] or Individual(species, level=level).default_moves()


GOOD_STATUS_MOVES = {
    "swordsdance", "nastyplot", "dragondance", "calmmind", "bulkup", "quiverdance", "shellsmash", "irondefense",
    "thunderwave", "willowisp", "toxic", "spore", "sleeppowder", "hypnosis", "stunspore", "recover", "roost",
    "slackoff", "softboiled", "synthesis", "moonlight", "morningsun", "leechseed", "protect", "agility",
    "coil", "honeclaws", "workup", "growth", "amnesia", "acidarmor", "cottonguard", "rest", "yawn",
    "confuseray", "glare", "milkdrink", "shoreup", "trick", "sunnyday", "raindance", "sandstorm", "snowscape",
}


# ---------------------------------------------------------------------------
# Wild encounters
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _encounter_table():
    """Every spawnable species, weighted by catch rate (common Pokémon appear more)."""
    table = []
    running_total = 0
    for sid, data in dex.species_data().items():
        if not dex.is_spawnable(data):
            continue
        species = Species.load_index(sid)
        weight = max(1, species.catch_rate)
        running_total += weight
        table.append((running_total, species))
    return table, running_total


def _wild_level(species: Species) -> int:
    """Pick a sensible level: evolved Pokémon show up at or above their evolution level."""
    low = 3
    d = species.data
    if d.get("evoLevel"):
        low = int(d["evoLevel"])
    elif d.get("prevo"):
        low = 20
        pre = species.prevo()
        if pre and pre.data.get("prevo"):
            low = 32
    if species.is_legendary or species.is_mythical:
        low = max(low, 45)
    high = max(low + 5, 40)
    return random.randint(low, min(high, 70))


WILD_HELD_ITEMS = (("oranberry", 30), ("sitrusberry", 12), ("cheriberry", 8), ("chestoberry", 8),
                   ("pechaberry", 8), ("rawstberry", 8), ("aspearberry", 8), ("persimberry", 6),
                   ("lumberry", 4), ("leppaberry", 4), ("liechiberry", 1), ("salacberry", 1),
                   ("petayaberry", 1), ("ganlonberry", 1), ("apicotberry", 1))
WILD_ITEM_CHANCE = 0.08


def random_wild_item(rng: Optional[random.Random] = None) -> Optional[str]:
    """Wild Pokémon sometimes hold a berry, which you keep if you catch them."""
    rng = rng or random
    if rng.random() >= WILD_ITEM_CHANCE:
        return None
    keys, weights = zip(*WILD_HELD_ITEMS)
    return rng.choices(keys, weights=weights)[0]


def random_encounter() -> Individual:
    """Legacy helper: a random wild Pokémon with no biome or time of day (see spawns.py)."""
    table, total = _encounter_table()
    if not table:
        raise RuntimeError("Encounter table is empty; ensure data/species.json is present.")
    progress = random.randint(1, total)
    for threshold, species in table:
        if progress <= threshold:
            return Individual(species, level=_wild_level(species))
    return Individual(table[-1][1], level=_wild_level(table[-1][1]))
