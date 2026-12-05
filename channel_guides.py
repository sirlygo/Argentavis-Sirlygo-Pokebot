"""
The intro message Mew posts at the top of each of its channels, so every
channel explains what it's for and which commands to use there.

post_all() posts a guide in each channel Mew uses (made by Quick Setup or
picked in /setup) that doesn't have one yet, or updates the ones it posted
before (their ids are kept in the server's settings as "guides").
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import discord

import guild_config

RED, GREEN, ORANGE, GOLD, PURPLE = 0xE12005, 0x3BA55C, 0xE67E22, 0xE5A50A, 0x5B6EE1


def _links(guild: discord.Guild) -> Dict[str, str]:
    """Mentions of the channels Mew uses, for cross-links between guides."""
    config = guild_config.get(guild.id)

    def mention(cid) -> Optional[str]:
        return f"<#{cid}>" if cid and guild.get_channel(cid) else None

    ids = config.get("channel_ids") or {}
    spawns = [m for m in (mention(c) for c in config.get("spawn_channels", [])) if m]
    links = {
        "wild": ", ".join(spawns) if spawns else None,
        "arena": mention(config.get("battle_channel")),
        "center": mention(ids.get("center")),
        "gym": mention(config.get("gym_channel")),
        "leaderboard": mention(config.get("leaderboard_channel")),
        "auction": mention(config.get("auction_channel")),
    }
    links.update(_spawn_wording(guild.id))
    return {k: v for k, v in links.items() if v}


def _every(seconds: int) -> str:
    minutes = seconds // 60
    return "hour" if minutes == 60 else f"{minutes} minutes"


def _spawn_wording(guild_id: int) -> Dict[str, str]:
    """How this server's wild Pokémon appear: "when" fits in a sentence, "how" opens the wild guide."""
    rate = guild_config.get(guild_id).get("spawn_rate", "normal")
    interval = guild_config.timed_interval(guild_id)
    if rate == "off":
        return {"spawn_when": "(wild spawns are paused right now)",
                "spawn_how": "Wild spawns are paused right now. An admin can turn them back on in `/setup`."}
    if interval:
        return {"spawn_when": f"about every {_every(interval)}",
                "spawn_how": f"A wild Pokémon turns up here about every **{_every(interval)}**. "
                             "The exact time is random, so check back often!"}
    chance = guild_config.spawn_probability(guild_id) * 100
    return {"spawn_when": "as people chat",
            "spawn_how": f"Keep chatting: every message has a **{chance:g}%** chance to make a wild Pokémon appear."}


def welcome(links: Dict[str, str]) -> discord.Embed:
    spawn = links.get("wild", "the spawn channel")
    arena = f" in {links['arena']}" if "arena" in links else ""
    more = []
    if "gym" in links:
        more.append(f"🏟️ Gym battles: {links['gym']}")
    if "auction" in links:
        more.append(f"💰 Auction house: {links['auction']}")
    if "leaderboard" in links:
        more.append(f"🏆 Leaderboard: {links['leaderboard']}")
    return discord.Embed(
        title="🌴 Welcome to your Pokémon adventure!",
        color=RED,
        description=(
            f"Wild Pokémon appear in {spawn} {links.get('spawn_when', 'every so often')}, "
            "and chatting earns you **BP** to spend in the shop.\n\n"
            "**Getting started**\n"
            "1. `/starter` to choose your first partner from any region, and `/profile` for your trainer card\n"
            "2. Catch wild Pokémon with the ball buttons (you get 5 Poké Balls), or battle them first to weaken them\n"
            "3. `/party view` to see your team, `/summary` to check stats, IVs and nature\n"
            f"4. `/battle @someone` to challenge another trainer{arena}\n"
            "5. `/dex` to track your Pokédex progress\n\n"
            "**Every day:** `/daily` for a reward and `/quests` for daily and weekly quests.\n"
            "**Shopping:** `/shop`, `/buy` and `/bag`.\n"
            + ("\n".join(more) + "\n" if more else "")
            + "\nType `/` to see every command, or use `/help`."
        ),
    )


def wild(links: Dict[str, str]) -> discord.Embed:
    em = discord.Embed(
        title="🌿 Wild Pokémon appear here!",
        color=GREEN,
        description=(
            links.get("spawn_how", "Wild Pokémon turn up here at random every so often, so check back!") + "\n\n"
            "**When one shows up**\n"
            "⚔️ **Battle** it with your party to weaken it first (easier to catch)\n"
            "🔴 **Poké Ball** · 🔵 **Great Ball** · 🟡 **Ultra Ball** to throw one straight away\n"
            "It runs away after 10 minutes, so be quick!\n\n"
            "**Good to know**\n"
            "• Rarer Pokémon (pseudo-legendaries, legendaries, mythicals) appear only now and then\n"
            "• Each channel can have a biome: matching types appear much more often\n"
            "• Dark and Ghost types come out more at night\n"
            "• Shinies are 1 in 4,096, and some wild Pokémon hold an item\n\n"
            "No balls left? `/shop` and `/buy` · Check your catch with `/summary`"
        ),
    )
    return em


def arena(links: Dict[str, str]) -> discord.Embed:
    return discord.Embed(
        title="⚔️ Battle Arena",
        color=PURPLE,
        description=(
            "Trainer battles are posted here.\n\n"
            "**Start a battle**\n"
            "`/battle opponent:@trainer`: they have to press **Accept**\n"
            "`level:` sets everyone to Lv 5, 50 or 100 · `ranked: True` for a rated Lv 50 battle (no bag items)\n\n"
            "**During a battle**\n"
            "Press **Fight**, **Pokémon** or **Bag**: your menu is private, so your opponent can't see your pick.\n"
            "Once per battle you can **🧬 Mega Evolve**, use a **💠 Z-Move** or **💎 Terastallize** "
            "(turn it on in the move menu).\n"
            "Give your Pokémon items with `/hold`. `/forfeit` gives up.\n\n"
            "Ranked results go on `/leaderboard board: ranked`"
            + (f" and in {links['leaderboard']}" if "leaderboard" in links else "") + "."
        ),
    )


def gym(links: Dict[str, str]) -> discord.Embed:
    import gyms
    leaders = "\n".join(f"{g.emoji} **{g.name}** ({g.type}) · {g.badge} · up to Lv {g.level_cap}" for g in gyms.GYMS)
    league = ", ".join(f"{m.name} ({m.type})" for m in gyms.LEAGUE[:-1])
    champion = gyms.LEAGUE[-1]
    return discord.Embed(
        title="🏟️ Pokémon Gym",
        color=ORANGE,
        description=(
            "Gym Leader and Elite Four battles happen here.\n\n"
            "`/gym challenge` takes on your next Gym Leader · `/gym list` shows your badges\n\n"
            f"**The eight Gym Leaders**\n{leaders}\n\n"
            f"**With all 8 badges:** the Elite Four, {league}, then Champion {champion.name}, back to back. "
            "Lose once and you start the League again from the first member.\n\n"
            "Leaders use Mega Evolution, Z-Moves and Terastallizing too. Good luck!"
        ),
    )


def auction(links: Dict[str, str]) -> discord.Embed:
    import auction as auction_module
    fee = int(auction_module.FEE * 100)
    return discord.Embed(
        title="💰 Auction House",
        color=GOLD,
        description=(
            "Buy and sell Pokémon and items with other trainers.\n\n"
            "**Selling**\n"
            "`/auction sell` with a Pokémon or an item, a starting bid, an optional **Buy Now** price "
            "and how long it runs (1 hour to 2 days). Mew holds it until the auction ends.\n\n"
            "**Buying**\n"
            "Press **🔨 Bid** on a listing, or **🛒 Buy Now** to win it straight away. Your BP is held while "
            "you're winning; if someone outbids you, you get it back at once.\n\n"
            "**Rules**\n"
            f"• A bid in the last {auction_module.ANTI_SNIPE // 60} minutes extends the auction\n"
            "• The seller can cancel only while nobody has bid\n"
            f"• The seller pays a {fee}% fee · no bids means the lot goes back to the seller\n\n"
            "`/auction list` shows everything that's up right now."
        ),
    )


BUILDERS = {"center": welcome, "wild": wild, "arena": arena, "gym": gym, "auction": auction}


def targets(guild: discord.Guild) -> List[Tuple[str, discord.abc.Messageable]]:
    """(guide, channel) for every channel Mew uses. The leaderboard explains itself."""
    config = guild_config.get(guild.id)
    ids = config.get("channel_ids") or {}
    wanted: List[Tuple[str, Optional[int]]] = [("center", ids.get("center"))]
    wanted += [("wild", cid) for cid in config.get("spawn_channels", [])]
    wanted += [("arena", config.get("battle_channel")), ("gym", config.get("gym_channel")),
               ("auction", config.get("auction_channel"))]
    out, seen = [], set()
    for key, cid in wanted:
        channel = guild.get_channel(cid or 0)
        if channel is not None and (key, channel.id) not in seen:
            seen.add((key, channel.id))
            out.append((key, channel))
    return out


async def refresh_existing(guild: discord.Guild) -> None:
    """Re-render the guides Mew already posted (after a restart or a settings change). Never posts new ones."""
    links = _links(guild)
    guides = guild_config.get(guild.id).get("guides") or {}
    for key, channel in targets(guild):
        message_id = guides.get(f"{key}:{channel.id}")
        if message_id:
            try:
                await channel.get_partial_message(message_id).edit(embed=BUILDERS[key](links))
            except discord.HTTPException:
                pass  # deleted or no permission: 📘 Post Guides in /setup reposts it


async def refresh_loop(client: discord.Client) -> None:
    """Once after connecting, bring every posted guide up to date with this version's text."""
    await client.wait_until_ready()
    for guild in list(client.guilds):
        try:
            await refresh_existing(guild)
        except Exception as error:  # one server's problem shouldn't stop the others
            print(f"Guide refresh failed in {guild.id}: {error!r}")


async def post_all(guild: discord.Guild, update_existing: bool = False) -> Tuple[List[str], List[str], List[str]]:
    """Post missing guides (and refresh old ones if asked). Returns (posted, updated, failed) channel mentions."""
    links = _links(guild)
    guides = dict(guild_config.get(guild.id).get("guides") or {})
    posted, updated, failed = [], [], []
    for key, channel in targets(guild):
        slot = f"{key}:{channel.id}"
        embed = BUILDERS[key](links)
        if guides.get(slot):
            if not update_existing:
                continue
            try:
                await channel.get_partial_message(guides[slot]).edit(embed=embed)
                updated.append(channel.mention)
                continue
            except discord.NotFound:
                pass  # someone deleted it: post a new one
            except discord.HTTPException:
                failed.append(channel.mention)
                continue
        try:
            message = await channel.send(embed=embed)
        except discord.HTTPException:
            failed.append(channel.mention)
            continue
        guides[slot] = message.id
        posted.append(channel.mention)
        guild_config.update(guild.id, guides=dict(guides))
    return posted, updated, failed


def summary(posted: List[str], updated: List[str], failed: List[str]) -> str:
    parts = []
    if posted:
        parts.append("📘 Posted guides in " + ", ".join(posted) + ".")
    if updated:
        parts.append("Updated the guides in " + ", ".join(updated) + ".")
    if failed:
        parts.append("❌ I couldn't post in " + ", ".join(failed) + ": check my permissions there.")
    return " ".join(parts) or "Every channel already has its guide."
