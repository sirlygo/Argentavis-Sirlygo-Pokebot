import difflib
import os
import re
from functools import lru_cache
from typing import List, Optional, Tuple

import discobot_modules.text_coloring as tc
from db import USERS
from db import ITEMS
import embeds

"""
This module handles inventory and shop system.

Every JSON file in data/items/ is an item. Items have a name, price,
description and category (ball, medicine, evolution) plus effect fields:
catch_rate (balls), battle_heal / cures_status (medicine).
"""

CATEGORY_ORDER = ("ball", "medicine", "evolution")
CATEGORY_NAMES = {"ball": "Poké Balls", "medicine": "Medicine", "evolution": "Evolution Items"}


def _to_id(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


@lru_cache(maxsize=1)
def all_item_keys() -> Tuple[str, ...]:
    keys = [f[:-5] for f in os.listdir(ITEMS.path_prefix) if f.endswith(".json")]

    def sort_key(k):
        item = ITEMS[k]
        cat = item.get("category", "evolution")
        return (CATEGORY_ORDER.index(cat) if cat in CATEGORY_ORDER else 9, item.get("price", 0), item["name"])

    return tuple(sorted(keys, key=sort_key))


def items_in_category(category: str) -> List[str]:
    return [k for k in all_item_keys() if ITEMS[k].get("category") == category]


def resolve_item(text: str) -> Tuple[Optional[str], List[str]]:
    """Turn user text ("fire stone", "ultra ball") into an item key."""
    key = _to_id(text)
    keys = all_item_keys()
    if key in keys:
        return key, []
    close = difflib.get_close_matches(key, list(keys), n=3, cutoff=0.6)
    if close and difflib.SequenceMatcher(None, key, close[0]).ratio() >= 0.85:
        return close[0], []
    return None, [ITEMS[c]["name"] for c in close]


async def send_shop_screen(message, args=()):
    category = None
    if args:
        wanted = args[0].lower()
        for cat in CATEGORY_ORDER:
            if wanted.startswith(cat[:3]) or wanted in CATEGORY_NAMES[cat].lower():
                category = cat
        if wanted in ("balls", "pokeballs"):
            category = "ball"
        if wanted in ("evo", "stones", "evolution"):
            category = "evolution"
    em = embeds.shop(category)
    await message.reply(embed=em)


async def bag(message):
    await message.reply(embed=embeds.bag(message.author))


async def buy(message, item_key, qty: int = 1):
    uid = message.author.id
    if uid not in USERS:
        print(f"{tc.R}Cannot grant item {tc.W}\"{item_key}\"{tc.R} to user because there is no user with this uid:\n{tc.B}{uid}{tc.W}")
        return
    if item_key not in ITEMS:
        await message.reply("That item isn't in stock right now.")
        return
    qty = max(1, min(99, int(qty)))
    item = ITEMS[item_key]
    user = USERS[uid]
    item_name = item["name"]
    total = item["price"] * qty
    if user["bp"] < total:
        await message.reply(
            f"{qty}× {item_name} costs {total} BP and you have {user['bp']}. "
            "Come back when you're a little... *mmmm...* Richer."
        )
        return
    user_gain_item(uid, item_key, qty)
    user = USERS[uid]
    user["bp"] -= total
    USERS[uid] = user
    USERS.save_item(uid)
    plural = f"{qty}× " if qty > 1 else ""
    await message.reply(f"Here's your {plural}{item_name}! That'll be {total} BP. We hope to see you again!")


def user_item_count(uid, item_key):
    if uid not in USERS:
        return 0
    return USERS[uid].get("items", {}).get(item_key, 0)


def user_gain_item(uid, item_key, qty=1):
    """
    Grant an item to a user and save to db.

    Fail and print to the console if the user is invalid,
    or if negative items are passed.
    """
    if uid not in USERS:
        print(f"{tc.R}Cannot grant item {tc.W}\"{item_key}\"{tc.R} to user because there is no user with this uid:\n{tc.B}{uid}{tc.W}")
        return
    if qty < 0:
        print(f"{tc.O}Warning: tried to give {qty} {tc.W}\"{item_key}\"{tc.O} to user {tc.B}{uid}{tc.O}\nQuantity converted to positive.{tc.W}")
        qty = -qty
    user = USERS[uid]
    items = user.setdefault("items", {})
    items[item_key] = items.get(item_key, 0) + qty
    USERS[uid] = user
    USERS.save_item(uid)


def user_spend_item(uid, item_key, qty=1):
    """
    Take an item from a user and save to db.

    Return a bool that represents if the user successfully spent or didn't have enough.
    """
    if uid not in USERS:
        print(f"{tc.R}Cannot take item {tc.W}\"{item_key}\"{tc.R} from user because there is no user with this uid:\n{tc.B}{uid}{tc.W}")
        return False
    if qty < 0:
        qty = -qty
    user = USERS[uid]
    items = user.setdefault("items", {})
    if items.get(item_key, 0) < qty:
        return False
    items[item_key] -= qty
    USERS[uid] = user
    USERS.save_item(uid)
    return True
