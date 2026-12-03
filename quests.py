"""
/daily rewards with streaks, plus daily and weekly quests.

Quests are picked per player per day (and per week) and track progress
automatically: other modules call record(uid, event, ...) when something
happens (a catch, a battle win, a trade...). Rewards are collected with the
Claim button on /quests.

Days and weeks reset at midnight UTC.
"""
from __future__ import annotations

import datetime
import random
from typing import Dict, List, Optional, Tuple

import discord

from db import ITEMS, USERS

TYPES = ["Normal", "Fire", "Water", "Electric", "Grass", "Ice", "Fighting", "Poison", "Ground", "Flying",
         "Psychic", "Bug", "Rock", "Ghost", "Dragon", "Dark", "Steel", "Fairy"]
COMMON_TYPES = ["Normal", "Water", "Grass", "Bug", "Fire", "Poison", "Flying", "Electric", "Ground", "Rock"]

# kind: (text, daily amounts, weekly amounts, BP per unit)
QUEST_KINDS: Dict[str, Tuple[str, Tuple[int, ...], Tuple[int, ...], int]] = {
    "catch": ("Catch {n} Pokémon", (3, 5), (20, 30), 12),
    "catch_type": ("Catch {n} {type}-type Pokémon", (1, 2), (5, 8), 25),
    "win_wild": ("Defeat {n} wild Pokémon in battle", (2, 3), (15, 20), 15),
    "battle": ("Battle {n} times", (3, 5), (20, 25), 8),
    "win_trainer": ("Win {n} trainer battle(s) (players, gyms or the Elite Four)", (1,), (5,), 40),
    "evolve": ("Evolve {n} Pokémon", (1,), (3,), 40),
    "chat": ("Send {n} messages in a server with Mew", (20, 40), (200,), 1),
    "train": ("Do {n} EV training sessions", (5, 10), (40,), 4),
    "dex_new": ("Register {n} new Pokémon in your Pokédex", (1, 2), (8, 10), 25),
    "trade": ("Complete {n} trade(s)", (), (1, 2), 80),
    "win_gym": ("Beat a gym leader or Elite Four member {n} time(s)", (), (1, 3), 90),
}
DAILY_COUNT = 3
WEEKLY_COUNT = 2

DAILY_BERRIES = ("oranberry", "oranberry", "sitrusberry", "lumberry", "cheriberry", "pechaberry", "rawstberry")


def today(now: Optional[datetime.datetime] = None) -> datetime.date:
    return (now or datetime.datetime.now(datetime.timezone.utc)).date()


def week_key(day: datetime.date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def _until_reset(now: Optional[datetime.datetime] = None) -> str:
    now = now or datetime.datetime.now(datetime.timezone.utc)
    tomorrow = datetime.datetime.combine(now.date() + datetime.timedelta(days=1), datetime.time(),
                                         tzinfo=datetime.timezone.utc)
    left = int((tomorrow - now).total_seconds())
    return f"{left // 3600}h {left % 3600 // 60}m"


# ---------------------------------------------------------------------------
# Daily reward
# ---------------------------------------------------------------------------

def daily_reward(streak: int, rng: random.Random) -> Tuple[int, Dict[str, int]]:
    bp = 25 + 5 * min(streak - 1, 6)
    items = {rng.choice(DAILY_BERRIES): 1}
    if streak % 7 == 0:
        bp += 50
        items["ultraball"] = items.get("ultraball", 0) + 3
    elif streak % 3 == 0:
        items["greatball"] = items.get("greatball", 0) + 3
    else:
        items["pokeball"] = items.get("pokeball", 0) + 2
    return bp, items


def claim_daily(uid: int, now: Optional[datetime.datetime] = None) -> Tuple[bool, discord.Embed]:
    user = USERS[uid]
    day = today(now)
    info = user.setdefault("daily", {"last": None, "streak": 0, "best": 0})
    if info.get("last") == day.isoformat():
        em = discord.Embed(title="📅 Daily reward", color=0x99AAB5,
                           description=f"You already claimed today's reward. Come back in **{_until_reset(now)}**.\n"
                                       f"🔥 Streak: **{info.get('streak', 0)}** day(s)")
        return False, em
    yesterday = (day - datetime.timedelta(days=1)).isoformat()
    streak = info.get("streak", 0) + 1 if info.get("last") == yesterday else 1
    rng = random.Random(f"{uid}-{day.isoformat()}-daily")
    bp, items = daily_reward(streak, rng)
    info.update(last=day.isoformat(), streak=streak, best=max(info.get("best", 0), streak))
    user["bp"] = user.get("bp", 0) + bp
    for key, qty in items.items():
        user.setdefault("items", {})[key] = user["items"].get(key, 0) + qty
    USERS[uid] = user
    USERS.save_item(uid)
    lines = [f"🪙 **+{bp} BP**"] + [f"🎁 {qty}× {ITEMS[key]['name']}" for key, qty in items.items()]
    em = discord.Embed(title="📅 Daily reward claimed!", color=0xF1C40F, description="\n".join(lines))
    flame = "🔥" * min(streak, 7)
    em.add_field(name="Streak", value=f"{flame} **{streak}** day(s) (best: {info['best']})", inline=False)
    nxt = streak + 1
    bonus = "3 Ultra Balls + 50 BP bonus" if nxt % 7 == 0 else "3 Great Balls" if nxt % 3 == 0 else "2 Poké Balls"
    em.set_footer(text=f"Come back tomorrow to keep your streak. Tomorrow: {25 + 5 * min(nxt - 1, 6)} BP + {bonus}.")
    return True, em


# ---------------------------------------------------------------------------
# Quests
# ---------------------------------------------------------------------------

def _make_quest(kind: str, weekly: bool, rng: random.Random) -> dict:
    text, daily_amounts, weekly_amounts, per_unit = QUEST_KINDS[kind]
    n = rng.choice(weekly_amounts if weekly else daily_amounts)
    quest = {"kind": kind, "n": n, "progress": 0, "claimed": False}
    if kind == "catch_type":
        quest["type"] = rng.choice(COMMON_TYPES if not weekly else TYPES)
    bp = per_unit * n
    if weekly:
        bp = int(bp * 1.5)
    quest["bp"] = max(20, int(round(bp / 5.0) * 5))
    if weekly:
        quest["items"] = {rng.choice(["ultraball", "ultraball", "sitrusberry", "lumberry"]): 2}
    elif rng.random() < 0.35:
        quest["items"] = {rng.choice(["greatball", "oranberry", "sitrusberry"]): 1}
    return quest


def _generate(uid: int, key: str, weekly: bool) -> List[dict]:
    rng = random.Random(f"{uid}-{key}")
    kinds = [k for k, v in QUEST_KINDS.items() if (v[2] if weekly else v[1])]
    chosen = rng.sample(kinds, WEEKLY_COUNT if weekly else DAILY_COUNT)
    return [_make_quest(kind, weekly, rng) for kind in chosen]


def ensure(uid: int, now: Optional[datetime.datetime] = None) -> dict:
    """Refresh a player's quests if a new day or week has started. Returns the quest state."""
    user = USERS[uid]
    state = user.setdefault("quests", {})
    day = today(now)
    changed = False
    if state.get("day") != day.isoformat():
        state["day"] = day.isoformat()
        state["daily"] = _generate(uid, day.isoformat(), weekly=False)
        changed = True
    week = week_key(day)
    if state.get("week") != week:
        state["week"] = week
        state["weekly"] = _generate(uid, week, weekly=True)
        changed = True
    if changed:
        USERS[uid] = user
        USERS.save_item(uid)
    return state


def quest_text(quest: dict) -> str:
    return QUEST_KINDS[quest["kind"]][0].format(n=quest["n"], type=quest.get("type", ""))


def _matches(quest: dict, event: str, info: dict) -> bool:
    if quest["kind"] != event:
        return False
    if event == "catch_type":
        return quest.get("type") in info.get("types", ())
    return True


def record(uid: Optional[int], event: str, amount: int = 1, **info) -> List[str]:
    """Count progress towards quests. Returns the text of quests that were just completed."""
    if uid is None or uid not in USERS or amount <= 0:
        return []
    state = ensure(uid)
    user = USERS[uid]
    finished: List[str] = []
    events = [event]
    if event == "catch":
        events.append("catch_type")
    changed = False
    for bucket in ("daily", "weekly"):
        for quest in state.get(bucket, []):
            if quest["progress"] >= quest["n"]:
                continue
            if not any(_matches(quest, e, info) for e in events):
                continue
            quest["progress"] = min(quest["n"], quest["progress"] + amount)
            changed = True
            if quest["progress"] >= quest["n"]:
                finished.append(quest_text(quest))
    if changed:
        USERS[uid] = user
        USERS.save_item(uid)
    return finished


def claimable(uid: int) -> int:
    if uid not in USERS:
        return 0
    state = ensure(uid)
    return sum(1 for b in ("daily", "weekly") for q in state.get(b, []) if q["progress"] >= q["n"] and not q["claimed"])


def claim(uid: int) -> Tuple[int, Dict[str, int], List[str]]:
    state = ensure(uid)
    user = USERS[uid]
    bp, items, names = 0, {}, []
    for bucket in ("daily", "weekly"):
        for quest in state.get(bucket, []):
            if quest["progress"] >= quest["n"] and not quest["claimed"]:
                quest["claimed"] = True
                bp += quest["bp"]
                for key, qty in quest.get("items", {}).items():
                    items[key] = items.get(key, 0) + qty
                names.append(quest_text(quest))
    if names:
        user["bp"] = user.get("bp", 0) + bp
        for key, qty in items.items():
            user.setdefault("items", {})[key] = user["items"].get(key, 0) + qty
        user.setdefault("stats", {})["quests_done"] = user.get("stats", {}).get("quests_done", 0) + len(names)
        USERS[uid] = user
        USERS.save_item(uid)
    return bp, items, names


def _reward_text(quest: dict) -> str:
    parts = [f"{quest['bp']} BP"]
    for key, qty in quest.get("items", {}).items():
        if key in ITEMS:
            parts.append(f"{qty}× {ITEMS[key]['name']}")
    return " + ".join(parts)


def _quest_line(quest: dict) -> str:
    done = quest["progress"] >= quest["n"]
    mark = "✅" if quest["claimed"] else "🎁" if done else "▫️"
    filled = int(8 * quest["progress"] / quest["n"])
    bar = "🟩" * filled + "⬛" * (8 - filled)
    status = "claimed" if quest["claimed"] else "ready to claim!" if done else f"{quest['progress']}/{quest['n']}"
    return f"{mark} **{quest_text(quest)}**\n{bar} {status} · {_reward_text(quest)}"


def quests_embed(member, note: str = "", now: Optional[datetime.datetime] = None) -> discord.Embed:
    state = ensure(member.id, now)
    user = USERS[member.id]
    em = discord.Embed(title=f"🎯 {getattr(member, 'display_name', 'Trainer')}'s quests", color=0x2ECC71)
    if note:
        em.description = note
    em.add_field(name=f"Daily (resets in {_until_reset(now)})",
                 value="\n".join(_quest_line(q) for q in state.get("daily", [])) or "—", inline=False)
    day = today(now)
    days_left = 7 - day.isoweekday()
    em.add_field(name=f"Weekly (resets in {days_left}d {_until_reset(now)})",
                 value="\n".join(_quest_line(q) for q in state.get("weekly", [])) or "—", inline=False)
    streak = user.get("daily", {}).get("streak", 0)
    claimed_today = user.get("daily", {}).get("last") == day.isoformat()
    em.set_footer(text=f"🔥 Daily streak: {streak} · " + ("Daily reward claimed" if claimed_today
                                                          else "Your /daily reward is ready!"))
    return em

