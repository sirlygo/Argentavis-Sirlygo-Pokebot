from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import classes
import dex
from db import ITEMS, USERS
import economy
import embeds
import quests

STAT_DISPLAY = {
    "hp": "HP",
    "attack": "Attack",
    "defense": "Defense",
    "sp_attack": "Sp. Atk",
    "sp_defense": "Sp. Def",
    "speed": "Speed",
}

STAT_ALIASES = {
    "hp": "hp",
    "health": "hp",
    "atk": "attack",
    "attack": "attack",
    "def": "defense",
    "defense": "defense",
    "spd": "speed",
    "spe": "speed",
    "speed": "speed",
    "spa": "sp_attack",
    "spatk": "sp_attack",
    "sp_atk": "sp_attack",
    "specialattack": "sp_attack",
    "spdef": "sp_defense",
    "sp_def": "sp_defense",
    "specialdefense": "sp_defense",
}

TRAINING_COST = 5

"""This module handles user profiles, onboarding, and party management."""


def ensure_user_record(uid: int) -> Dict:
    """Ensure that a user record contains the latest structural fields."""
    if uid not in USERS:
        raise KeyError(f"User {uid} not found in database.")

    user = USERS[uid]
    changed = False

    if user.get("uid") != uid:
        user["uid"] = uid
        changed = True
    if "name" not in user:
        user["name"] = str(uid)
        changed = True
    if "bp" not in user:
        user["bp"] = 0
        changed = True
    if "items" not in user or not isinstance(user["items"], dict):
        user["items"] = {}
        changed = True
    if "pokemon" not in user or not isinstance(user["pokemon"], list):
        user["pokemon"] = []
        changed = True

    roster = user["pokemon"]
    ids_seen = set()
    for idx, data in enumerate(list(roster)):
        mon = classes.Individual.from_dict(data)
        if not mon:
            continue
        serialised = mon.to_dict()
        if serialised != data:
            roster[idx] = serialised
            changed = True
        ids_seen.add(serialised["uid"])

    if "party" not in user or not isinstance(user["party"], list):
        user["party"] = []
        changed = True

    filtered_party = [pid for pid in user["party"] if pid in ids_seen]
    if filtered_party != user["party"]:
        user["party"] = filtered_party
        changed = True

    if not user["party"] and roster:
        user["party"] = [entry.get("uid") for entry in roster[:6] if entry.get("uid")]
        changed = True

    if "battles" not in user or not isinstance(user["battles"], list):
        user["battles"] = []
        changed = True

    for key in ("dex_seen", "dex_caught"):
        if key not in user or not isinstance(user[key], list):
            user[key] = []
            changed = True
    owned = {entry.get("species") for entry in roster if isinstance(entry.get("species"), int)}
    missing_caught = owned - set(user["dex_caught"])
    if missing_caught:
        user["dex_caught"] = sorted(set(user["dex_caught"]) | missing_caught)
        changed = True
    missing_seen = set(user["dex_caught"]) - set(user["dex_seen"])
    if missing_seen:
        user["dex_seen"] = sorted(set(user["dex_seen"]) | missing_seen)
        changed = True

    if changed:
        USERS[uid] = user
        USERS.save_item(uid)

    return user


def update_display_name(member) -> None:
    """Persist the latest display name for leaderboard and embeds."""
    if not member or member.id not in USERS:
        return
    display_name = getattr(member, "display_name", None) or getattr(member, "name", None)
    if not display_name:
        return
    user = ensure_user_record(member.id)
    if user.get("name") != display_name:
        user["name"] = display_name
        USERS[member.id] = user
        USERS.save_item(member.id)


def get_display_name(uid: int) -> str:
    user = ensure_user_record(uid)
    return user.get("name", str(uid))


def roster_with_ids(uid: int) -> List[Tuple[str, classes.Individual]]:
    user = ensure_user_record(uid)
    roster: List[Tuple[str, classes.Individual]] = []
    for data in user["pokemon"]:
        mon = classes.Individual.from_dict(data)
        if mon:
            roster.append((mon.instance_id, mon))
    return roster


def get_party_members(uid: int) -> List[classes.Individual]:
    user = ensure_user_record(uid)
    roster_map = {mon_id: mon for mon_id, mon in roster_with_ids(uid)}
    party_members: List[classes.Individual] = []
    for mon_id in user.get("party", []):
        mon = roster_map.get(mon_id)
        if mon:
            party_members.append(mon)
    return party_members


def add_to_party(uid: int, index: int) -> Tuple[bool, str]:
    roster = roster_with_ids(uid)
    if not roster:
        return False, "You haven't caught any Pokémon yet. Try catching a wild one first!"
    if index < 1 or index > len(roster):
        return False, "That Pokémon index is out of range."
    mon_id, mon = roster[index - 1]
    user = ensure_user_record(uid)
    if mon_id in user["party"]:
        return False, f"{mon.get_title()} is already in your party."
    if len(user["party"]) >= 6:
        return False, "Your party is full. Remove a member first."
    user["party"].append(mon_id)
    USERS[uid] = user
    USERS.save_item(uid)
    return True, f"Added {mon.get_title()} to your party."


def remove_from_party(uid: int, slot: int) -> Tuple[bool, str]:
    user = ensure_user_record(uid)
    party = user.get("party", [])
    if not party:
        return False, "Your party is already empty."
    if slot < 1 or slot > len(party):
        return False, "That party slot doesn't exist yet."
    mon_id = party.pop(slot - 1)
    removed_mon: Optional[classes.Individual] = None
    for data in user["pokemon"]:
        if data.get("uid") == mon_id:
            removed_mon = classes.Individual.from_dict(data)
            break
    USERS[uid] = user
    USERS.save_item(uid)
    if removed_mon:
        return True, f"Removed {removed_mon.get_title()} from your party."
    return True, "Removed that party member."


def swap_party_members(uid: int, slot_a: int, slot_b: int) -> Tuple[bool, str]:
    user = ensure_user_record(uid)
    party = user.get("party", [])
    size = len(party)
    if size < 2:
        return False, "You need at least two party members to swap them."
    if not (1 <= slot_a <= size and 1 <= slot_b <= size):
        return False, "One of those party slots doesn't exist yet."
    if slot_a == slot_b:
        return False, "Those slots are the same Pokémon already."
    party[slot_a - 1], party[slot_b - 1] = party[slot_b - 1], party[slot_a - 1]
    USERS[uid] = user
    USERS.save_item(uid)
    return True, "Swapped those party members."


def set_party_slot(uid: int, mon_id: str, slot: int) -> Tuple[bool, str]:
    """Put an owned Pokémon in a party slot, swapping or replacing whoever is there."""
    user = ensure_user_record(uid)
    mon = dict(roster_with_ids(uid)).get(mon_id)
    if mon is None:
        return False, "You don't have that Pokémon any more."
    if not 1 <= slot <= 6:
        return False, "Party slots go from 1 to 6."
    # Slots follow what the player sees, so drop ids that no longer exist.
    party = [m.instance_id for m in get_party_members(uid)]
    index = min(slot - 1, len(party))
    replaced = None
    if mon_id in party:
        current = party.index(mon_id)
        index = min(index, len(party) - 1)
        if current == index:
            return False, f"{mon.get_title()} is already in slot {index + 1}."
        party[current], party[index] = party[index], party[current]
    elif index < len(party):
        replaced = dict(roster_with_ids(uid))[party[index]]
        party[index] = mon_id
    else:
        party.append(mon_id)
    user["party"] = party
    USERS[uid] = user
    USERS.save_item(uid)
    extra = f" {replaced.get_title()} went back to the box." if replaced else ""
    return True, f"{mon.get_title()} is now in slot {index + 1}.{extra}"


def remove_party_member(uid: int, mon_id: str) -> Tuple[bool, str]:
    party = [m.instance_id for m in get_party_members(uid)]
    if mon_id not in party:
        return False, "That Pokémon isn't in your party."
    user = ensure_user_record(uid)
    user["party"] = party
    return remove_from_party(uid, party.index(mon_id) + 1)


def auto_fill_party(uid: int) -> Tuple[bool, str]:
    roster = roster_with_ids(uid)
    if not roster:
        return False, "You haven't caught any Pokémon yet."
    user = ensure_user_record(uid)
    user["party"] = [mon_id for mon_id, _ in roster[:6]]
    USERS[uid] = user
    USERS.save_item(uid)
    count = min(len(roster), 6)
    return True, f"Filled your party with the first {count} Pokémon in your collection."


def catch_pokemon(uid: int, mon: classes.Individual, ball: Optional[str] = None, count_quest: bool = True) -> List[str]:
    """Add a Pokémon to a player's collection. Returns any quests this completed."""
    user = ensure_user_record(uid)
    if ball or not mon.caught_at:
        mon.mark_caught(ball or mon.ball or "pokeball")
    user.setdefault("pokemon", []).append(mon.to_dict())
    if len(user.setdefault("party", [])) < 6:
        user["party"].append(mon.instance_id)
    num = mon.species.pokedex_number
    new_entry = num not in user.get("dex_caught", [])
    user["dex_caught"] = sorted(set(user.get("dex_caught", [])) | {num})
    user["dex_seen"] = sorted(set(user.get("dex_seen", [])) | {num})
    USERS[uid] = user
    USERS.save_item(uid)
    if not count_quest:
        return []
    done = quests.record(uid, "catch", types=mon.species.types)
    if new_entry:
        done += quests.record(uid, "dex_new")
    return done


# ---------------------------------------------------------------------------
# Pokédex tracking
# ---------------------------------------------------------------------------

def mark_seen(uid: Optional[int], species_list) -> None:
    if uid is None or uid not in USERS:
        return
    user = ensure_user_record(uid)
    nums = {s.pokedex_number for s in species_list if s is not None}
    if not nums - set(user["dex_seen"]):
        return
    user["dex_seen"] = sorted(set(user["dex_seen"]) | nums)
    USERS[uid] = user
    USERS.save_item(uid)


def mark_caught_species(uid: Optional[int], species) -> None:
    """Register a species as obtained (e.g. after evolving)."""
    if uid is None or uid not in USERS or species is None:
        return
    user = ensure_user_record(uid)
    num = species.pokedex_number
    if num in user["dex_caught"] and num in user["dex_seen"]:
        return
    user["dex_caught"] = sorted(set(user["dex_caught"]) | {num})
    user["dex_seen"] = sorted(set(user["dex_seen"]) | {num})
    USERS[uid] = user
    USERS.save_item(uid)
    quests.record(uid, "dex_new")


def dex_status(uid: int, num: int) -> str:
    if uid not in USERS:
        return ""
    user = ensure_user_record(uid)
    if num in user.get("dex_caught", []):
        return "caught"
    if num in user.get("dex_seen", []):
        return "seen"
    return ""


# ---------------------------------------------------------------------------
# Collection helpers
# ---------------------------------------------------------------------------

def get_collection_mon(uid: int, index: int) -> Tuple[Optional[int], Optional[classes.Individual]]:
    """1-based collection index -> (roster position, Individual)."""
    user = ensure_user_record(uid)
    roster = user.get("pokemon", [])
    if index < 1 or index > len(roster):
        return None, None
    mon = classes.Individual.from_dict(roster[index - 1])
    return (index - 1, mon) if mon else (None, None)


def save_collection_mon(uid: int, position: int, mon: classes.Individual) -> None:
    user = ensure_user_record(uid)
    user["pokemon"][position] = mon.to_dict()
    USERS[uid] = user
    USERS.save_item(uid)


BATTLE_FIELDS = ("species", "form", "level", "experience", "evs", "moves", "ability", "friendship")


def save_battle_party(uid: int, individuals, consumed: Optional[Dict[str, str]] = None) -> None:
    """
    Write back what changed during a battle (exp, level, EVs, evolution, new
    moves, friendship) onto the stored Pokémon. Only those fields are copied,
    so a nickname or held item changed mid-battle isn't overwritten.
    `consumed` maps instance id -> item key used up in the battle.
    """
    user = ensure_user_record(uid)
    by_id = {mon.instance_id: mon for mon in individuals}
    consumed = consumed or {}
    for pos, entry in enumerate(user.get("pokemon", [])):
        mon = by_id.get(entry.get("uid"))
        if not mon:
            continue
        fresh = mon.to_dict()
        for key in BATTLE_FIELDS:
            entry[key] = fresh[key]
        used = consumed.get(entry.get("uid"))
        if used and entry.get("item") == used:
            entry["item"] = ""
        user["pokemon"][pos] = entry
    USERS[uid] = user
    USERS.save_item(uid)


@dataclass
class Reply:
    """What a command wants to send back. Slash commands turn this into an interaction response."""
    content: Optional[str] = None
    embed: Optional[object] = None
    ok: bool = True
    ephemeral: bool = False


def error(text: str) -> Reply:
    return Reply(text, ok=False, ephemeral=True)


def collection_choices(uid: int, current: str = "", limit: int = 25) -> List[Tuple[str, int]]:
    """(label, 1-based index) pairs for autocomplete over a user's collection."""
    if uid not in USERS:
        return []
    current = current.lower().strip()
    out = []
    for idx, data in enumerate(ensure_user_record(uid).get("pokemon", []), start=1):
        mon = classes.Individual.from_dict(data)
        if not mon:
            continue
        label = f"{idx}. {mon.display()}"
        if not current or current in label.lower():
            out.append((label[:100], idx))
        if len(out) >= limit:
            break
    return out


def _find(uid: int, index: int):
    pos, mon = get_collection_mon(uid, index)
    if mon is None:
        return None, None, error("I couldn't find that Pokémon in your collection. Check `/box`.")
    return pos, mon, None


def set_nickname(uid: int, index: int, name: Optional[str]) -> Reply:
    pos, mon, err = _find(uid, index)
    if err:
        return err
    name = (name or "").strip()[:20]
    mon.nickname = name or None
    save_collection_mon(uid, pos, mon)
    if not name:
        return Reply(f"Your {mon.species.name} no longer has a nickname.")
    return Reply(f"Your {mon.species.name} is now known as **{mon.get_name()}**!")


def release(uid: int, index: int, confirm: bool) -> Reply:
    pos, mon, err = _find(uid, index)
    if err:
        return err
    if not confirm:
        return Reply(f"Are you sure you want to release **{mon.display()}**? Run the command again with `confirm: True`.",
                     ephemeral=True, ok=False)
    if len(ensure_user_record(uid)["pokemon"]) <= 1:
        return error("You can't release your last Pokémon!")
    user = ensure_user_record(uid)
    user["pokemon"].pop(pos)
    user["party"] = [pid for pid in user["party"] if pid != mon.instance_id]
    USERS[uid] = user
    USERS.save_item(uid)
    extra = ""
    if mon.held_item and mon.held_item in ITEMS:
        economy.user_gain_item(uid, mon.held_item, 1)
        extra = f" Its {ITEMS[mon.held_item]['name']} was returned to your bag."
    return Reply(f"{mon.get_name()} was released. Bye-bye, {mon.get_name()}!{extra}")


HOLDABLE_CATEGORIES = ("held", "berry", "evolution", "mega", "zcrystal")
NOT_HOLDABLE = {"terashard"}


def holdable_items(uid: int) -> List[str]:
    """Item keys in the bag that a Pokémon can hold."""
    if uid not in USERS:
        return []
    bag = ensure_user_record(uid).get("items", {})
    return [k for k, qty in bag.items() if qty > 0 and k in ITEMS and ITEMS[k].get("category") in HOLDABLE_CATEGORIES
            and k not in NOT_HOLDABLE]


def give_item(uid: int, index: int, item: str) -> Reply:
    pos, mon, err = _find(uid, index)
    if err:
        return err
    key, suggestions = economy.resolve_item(item)
    if not key:
        hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
        return error(f"I don't know that item.{hint}")
    data = ITEMS[key]
    if data.get("category") not in HOLDABLE_CATEGORIES or key in NOT_HOLDABLE:
        if key == "terashard":
            return error("Tera Shards aren't held: use `/teratype` to change a Pokémon's Tera Type.")
        return error(f"{data['name']} can't be held. Poké Balls and medicine are used from the bag.")
    if not economy.user_spend_item(uid, key, 1):
        return error(f"You don't have a {data['name']}. Check `/bag` or `/shop`.")
    returned = ""
    if mon.held_item and mon.held_item in ITEMS:
        economy.user_gain_item(uid, mon.held_item, 1)
        returned = f" It was holding {ITEMS[mon.held_item]['name']}, which went back to your bag."
    mon.held_item = key
    save_collection_mon(uid, pos, mon)
    note = ""
    base = data.get("mega_base")
    if base and mon.species.name != base:
        note = f"\n⚠️ Only {base} can use it, so it does nothing for {mon.species.name}."
    return Reply(f"{mon.get_name()} is now holding **{data['name']}**.{returned}\n*{data.get('description', '')}*{note}")


def set_tera_type(uid: int, index: int, tera_type: str) -> Reply:
    pos, mon, err = _find(uid, index)
    if err:
        return err
    if mon.tera_type == tera_type:
        return error(f"{mon.get_name()}'s Tera Type is already {tera_type}.")
    if not economy.user_spend_item(uid, "terashard", 1):
        return error("You need a **Tera Shard** for that. Buy one with `/buy item: Tera Shard`.")
    old = mon.tera_type
    mon.tera_type = tera_type
    save_collection_mon(uid, pos, mon)
    return Reply(f"💎 {mon.get_name()}'s Tera Type changed from {old} to **{tera_type}**. "
                 "It can Terastallize into it once per battle.")


def take_item(uid: int, index: int) -> Reply:
    pos, mon, err = _find(uid, index)
    if err:
        return err
    if not mon.held_item:
        return error(f"{mon.get_name()} isn't holding anything.")
    key = mon.held_item
    mon.held_item = None
    save_collection_mon(uid, pos, mon)
    if key in ITEMS:
        economy.user_gain_item(uid, key, 1)
        return Reply(f"You took the **{ITEMS[key]['name']}** from {mon.get_name()} and put it in your bag.")
    return Reply(f"You took the item from {mon.get_name()}.")


LEARN_COST_OTHER = 50


def learnable_move_choices(uid: int, index: Optional[int], current: str = "", limit: int = 25) -> List[Tuple[str, str]]:
    """Autocomplete for /learn: moves the chosen Pokémon can learn right now."""
    current = dex.to_id(current)
    mon = get_collection_mon(uid, index)[1] if index else None
    if mon is None:
        ids = [m for m in dex.moves_data() if current in m]
        return [(dex.get_move(m)["name"], m) for m in ids[:limit]]
    ls = mon.species.learnset()
    out = []
    for lvl, mv in ls.get("levelup", []):
        if lvl <= mon.level and mv not in mon.moves and current in mv and dex.get_move(mv):
            out.append((f"{dex.get_move(mv)['name']} (level-up, free)", mv))
    for mv in ls.get("other", []):
        if mv not in mon.moves and current in mv and dex.get_move(mv):
            out.append((f"{dex.get_move(mv)['name']} (TM/tutor, {LEARN_COST_OTHER} BP)", mv))
    return list(dict.fromkeys(out))[:limit]


def learn_move(uid: int, index: int, move_name: str, slot: Optional[int] = None) -> Reply:
    pos, mon, err = _find(uid, index)
    if err:
        return err
    move, suggestions = dex.search_move(move_name)
    if not move:
        hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
        return error(f"I don't know that move.{hint}")
    move_id = move["id"]
    if move_id in mon.moves:
        return error(f"{mon.get_name()} already knows {move['name']}!")
    ls = mon.species.learnset()
    levelup = {mv: lvl for lvl, mv in reversed(ls.get("levelup", []))}
    cost = 0
    if move_id in levelup:
        if levelup[move_id] > mon.level:
            return error(f"{mon.get_name()} learns {move['name']} at Lv{levelup[move_id]}.")
    elif move_id in ls.get("other", []):
        cost = LEARN_COST_OTHER
    else:
        return error(f"{mon.species.name} can't learn {move['name']}.")
    if len(mon.moves) >= 4 and slot is None:
        return error(
            f"{mon.get_name()} already knows 4 moves: {', '.join(mon.get_move_names())}. "
            "Pick which slot (1-4) to forget with the `forget_slot` option."
        )
    user = ensure_user_record(uid)
    if cost and user.get("bp", 0) < cost:
        return error(f"Teaching {move['name']} costs {cost} BP. You have {user.get('bp', 0)}.")
    forgotten = ""
    if len(mon.moves) >= 4:
        if not 1 <= slot <= 4:
            return error("Pick a move slot between 1 and 4.")
        forgotten = dex.get_move(mon.moves[slot - 1])["name"]
        mon.moves[slot - 1] = move_id
    else:
        mon.moves.append(move_id)
    if cost:
        user["bp"] -= cost
    save_collection_mon(uid, pos, mon)
    text = f"1, 2, and… Poof! {mon.get_name()} forgot {forgotten} and… " if forgotten else ""
    text += f"{mon.get_name()} learned **{move['name']}**!"
    if cost:
        text += f" (-{cost} BP)"
    return Reply(text)


def evolve(uid: int, index: int, item: Optional[str] = None, target: Optional[str] = None) -> Reply:
    pos, mon, err = _find(uid, index)
    if err:
        return err
    item_key, _ = economy.resolve_item(item) if item else (None, [])
    owned_item = item_key if item_key and economy.user_item_count(uid, item_key) > 0 else None
    options = mon.evolution_options(owned_item)
    if not options:
        return error(f"{mon.species.name} doesn't evolve.")
    target_species = classes.Species.load_index(target) if target else None
    ready = [(t, m) for t, m, ok in options if ok]
    if target_species:
        ready = [(t, m) for t, m in ready if t == target_species]
    if not ready:
        lines = [f"• **{t.name}** — {m}" for t, m, _ in options]
        tip = f"\nYou don't have a {item}. Check `/shop`." if item and not owned_item else ""
        return error(f"{mon.get_name()} isn't ready to evolve yet. Ways it can evolve:\n" + "\n".join(lines) + tip)
    if len(ready) > 1 and not target_species:
        names = ", ".join(t.name for t, _ in ready)
        return error(f"{mon.get_name()} can evolve into: {names}. Pick one with the `into` option.")
    target_sp, _ = ready[0]
    needed = dex.to_id(target_sp.data.get("evoItem", "")) if target_sp.data.get("evoItem") else None
    evo_type = target_sp.data.get("evoType")
    if evo_type in ("levelHold", "trade") and needed and mon.held_item and dex.to_id(mon.held_item) == needed:
        mon.held_item = None  # the held item is used up
        if evo_type == "trade" and owned_item == "linkingcord" and not economy.user_spend_item(uid, owned_item, 1):
            return error("You don't have that item anymore!")
    elif owned_item and evo_type in ("useItem", "levelHold", "trade"):
        if not economy.user_spend_item(uid, owned_item, 1):
            return error("You don't have that item anymore!")
    old_name = mon.species.name
    mon.evolve(target_sp)
    events = {"moves": []}
    mon._learn_level_moves(0, 0, events, evolved=True)
    save_collection_mon(uid, pos, mon)
    mark_caught_species(uid, target_sp)
    quests.record(uid, "evolve")
    extra = ("\n" + "\n".join(f"{mon.get_name()} {e}" for e in events["moves"])) if events["moves"] else ""
    return Reply(f"What? {old_name} is evolving!\nCongratulations! Your {old_name} evolved into **{target_sp.name}**!{extra}",
                 embed=embeds.pokemon_summary(mon))


def moves_view(uid: int, index: int) -> Reply:
    _, mon, err = _find(uid, index)
    if err:
        return err
    return Reply(embed=embeds.movepool(mon, index))


def summary(uid: int, index: int) -> Reply:
    _, mon, err = _find(uid, index)
    if err:
        return err
    return Reply(embed=embeds.pokemon_summary(mon))


def box(member, page: int = 1) -> Reply:
    roster = [mon for _, mon in roster_with_ids(member.id)]
    return Reply(embed=embeds.box(member, roster, page or 1))


def _resolve_stat_key(token: str) -> Optional[str]:
    if not token:
        return None
    normalised = token.replace("-", "").replace("_", "").lower()
    return STAT_ALIASES.get(normalised)


def train_pokemon(uid: int, slot: int, stat_key: str, sessions: int = 1) -> Tuple[bool, str, Optional[classes.Individual]]:
    user = ensure_user_record(uid)
    party = user.get("party", [])
    if not party:
        return False, "You don't have any Pokémon in your party yet.", None
    if slot < 1 or slot > len(party):
        return False, "That party slot doesn't exist yet.", None

    mon_id = party[slot - 1]
    roster = user.get("pokemon", [])
    mon_index: Optional[int] = None
    mon_obj: Optional[classes.Individual] = None
    for idx, entry in enumerate(roster):
        if entry.get("uid") == mon_id:
            mon_index = idx
            mon_obj = classes.Individual.from_dict(entry)
            break
    if mon_index is None or not mon_obj:
        return False, "I couldn't find that Pokémon in your collection.", None

    current = mon_obj.evs.get(stat_key, 0)
    per_stat_cap = 252
    remaining_stat_capacity = max(0, per_stat_cap - current)
    remaining_total_capacity = mon_obj.remaining_ev_capacity()
    if remaining_stat_capacity <= 0:
        return False, f"{mon_obj.get_title()} has already maxed out {STAT_DISPLAY[stat_key]} training.", None
    if remaining_total_capacity <= 0:
        return False, f"{mon_obj.get_title()} has already reached the total EV limit.", None

    sessions = max(1, int(sessions))
    requested_gain = sessions * 4
    gain_cap = min(remaining_stat_capacity, remaining_total_capacity)
    gain = min(requested_gain, gain_cap)
    if gain <= 0:
        return False, f"{mon_obj.get_title()} can't gain any more EVs right now.", None

    sessions_used = max(1, math.ceil(gain / 4))
    cost = sessions_used * TRAINING_COST
    if user.get("bp", 0) < cost:
        plural = "s" if sessions_used != 1 else ""
        return False, f"You need {cost} BP to run {sessions_used} training session{plural}.", None

    mon_obj.evs[stat_key] = min(per_stat_cap, mon_obj.evs.get(stat_key, 0) + gain)
    overflow = mon_obj.total_evs() - 510
    if overflow > 0:
        mon_obj.evs[stat_key] = max(0, mon_obj.evs[stat_key] - overflow)

    user["bp"] = user.get("bp", 0) - cost
    user["pokemon"][mon_index] = mon_obj.to_dict()
    USERS[uid] = user
    USERS.save_item(uid)
    quests.record(uid, "train", sessions_used)

    stat_name = STAT_DISPLAY[stat_key]
    stats = mon_obj.get_stats()
    message = (
        f"Trained {mon_obj.get_title()} in {stat_name}! +{gain} EVs ({mon_obj.evs[stat_key]} total) "
        f"for {cost} BP. {stat_name} is now {stats.get(stat_key, 0)}."
    )
    if mon_obj.remaining_ev_capacity() <= 0 or mon_obj.evs[stat_key] >= per_stat_cap:
        message += " They can't train further in that area."

    return True, message, mon_obj


def adjust_bp(uid: int, delta: int) -> int:
    user = ensure_user_record(uid)
    user["bp"] = user.get("bp", 0) + delta
    USERS[uid] = user
    USERS.save_item(uid)
    return user["bp"]


def record_battle(uid: int, outcome: str, context: Dict) -> None:
    if uid not in USERS:
        return
    user = ensure_user_record(uid)
    entry = {"outcome": outcome, "context": context, "timestamp": time.time()}
    user.setdefault("battles", []).append(entry)
    user["battles"] = user["battles"][-50:]
    USERS[uid] = user
    USERS.save_item(uid)


def train(uid: int, slot: int, stat_key: str, sessions: int = 1) -> Reply:
    if stat_key not in STAT_DISPLAY:
        stat_key = _resolve_stat_key(stat_key)
    if not stat_key:
        return error("I couldn't tell which stat you meant. Try HP, Attack, Defense, SpAtk, SpDef, or Speed.")
    success, response, mon = train_pokemon(uid, slot, stat_key, max(1, min(63, sessions)))
    if not success:
        return error(response)
    return Reply(response, embed=embeds.pokemon_summary(mon))


def party_action(member, action: str = "view", a: Optional[int] = None, b: Optional[int] = None) -> Reply:
    uid = member.id
    response = ""
    ok = True
    if action == "add":
        ok, response = add_to_party(uid, a or 0)
    elif action == "remove":
        ok, response = remove_from_party(uid, a or 0)
    elif action == "swap":
        ok, response = swap_party_members(uid, a or 0, b or 0)
    elif action == "auto":
        ok, response = auto_fill_party(uid)
    if not ok:
        return error(response)
    party_members = get_party_members(uid)
    roster_members = [mon for _, mon in roster_with_ids(uid)]
    return Reply(embed=embeds.party(member, party_members, roster_members, note=response))


def register(member) -> bool:
    """Make sure a Discord member has a profile. Returns True if they're new."""
    new = member.id not in USERS
    if new:
        new_user(member)
    ensure_user_record(member.id)
    update_display_name(member)
    return new


def new_user(user) -> None:
    # Possibly using a class in addition to this
    # might help with if i ever must change the user struct?
    u = {}
    u["uid"] = user.id

    # Persist a readable name for embeds such as leaderboards.
    display_name = getattr(user, "display_name", None) or getattr(user, "name", None)
    u["name"] = display_name or str(user.id)

    u["bp"] = 0

    u["items"] = {"pokeball": 5}

    u["pokemon"] = []
    u["party"] = []

    u["battles"] = []

    USERS[user.id] = u
    USERS.save_item(user.id)
