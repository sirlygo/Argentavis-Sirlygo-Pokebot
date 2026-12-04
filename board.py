"""
The live leaderboard: one message in a server's leaderboard channel that Mew
keeps up to date (every UPDATE_EVERY seconds, and right after /setup changes).

The message id is stored in the server's settings, so after a restart Mew
edits the same message instead of posting a new one.
"""
from __future__ import annotations

import asyncio
import time
from typing import Callable, List, Optional, Tuple

import discord

import db
import dex
import embeds
import guild_config
import ranked

UPDATE_EVERY = 10 * 60
TOP = 5
MEDALS = ("🥇", "🥈", "🥉", "4.", "5.")


def _top(score: Callable[[dict], object], value: Callable[[dict], str],
         keep: Optional[Callable[[dict], bool]] = None) -> str:
    entries = [(uid, u) for uid, u in db.USERS.all_items() if keep is None or keep(u)]
    entries.sort(key=lambda e: score(e[1]), reverse=True)
    lines = [f"{MEDALS[i]} **{u.get('name', f'User {uid}')[:32]}** · {value(u)}"
             for i, (uid, u) in enumerate(entries[:TOP])]
    return "\n".join(lines) or "*Nobody yet*"


def _ranked_games(user: dict) -> int:
    r = user.get("ranked") or {}
    return r.get("wins", 0) + r.get("losses", 0) + r.get("draws", 0)


def board_embed(guild: discord.Guild) -> discord.Embed:
    """The leaderboard for a server (its own profiles if it keeps them separate)."""
    with db.scoped(db.scope_for_guild(guild.id)):
        em = discord.Embed(title=f"🏆 {guild.name} Leaderboard", color=0xF1C40F, description=(
            "The top trainers in this server. Mew updates this board every 10 minutes.\n"
            "Climb it by catching Pokémon (`/dex`), winning ranked battles (`/battle ranked: True`), "
            "earning badges (`/gym challenge`) and saving up BP. See the full lists with `/leaderboard`."))
        em.add_field(name="📖 Pokédex", inline=True, value=_top(
            lambda u: len(u.get("dex_caught", [])), lambda u: f"{len(u.get('dex_caught', []))}/{dex.MAX_DEX}"))
        em.add_field(name="🪙 Richest", inline=True, value=_top(
            lambda u: u.get("bp", 0), lambda u: f"{u.get('bp', 0):,} BP"))
        em.add_field(name="​", value="​", inline=False)
        em.add_field(name="📈 Ranked", inline=True, value=_top(
            lambda u: u["ranked"]["rating"],
            lambda u: f"{u['ranked']['rating']} ({ranked.tier(u['ranked']['rating'])[0]})",
            keep=lambda u: _ranked_games(u) > 0))
        em.add_field(name="🏅 League", inline=True, value=_top(
            lambda u: (u.get("league", {}).get("champion", 0), len(u.get("league", {}).get("badges", []))),
            lambda u: f"{len(u.get('league', {}).get('badges', []))} badges"
                      + (f" · 👑×{u['league']['champion']}" if u.get("league", {}).get("champion") else ""),
            keep=lambda u: bool(u.get("league", {}).get("badges"))))
        em.add_field(name="​", value="​", inline=False)
        em.add_field(name="⚔️ Most wins", inline=True, value=_top(
            embeds.user_wincount, lambda u: f"{embeds.user_wincount(u)} wins",
            keep=lambda u: embeds.user_wincount(u) > 0))
        em.add_field(name="🎒 Collectors", inline=True, value=_top(
            lambda u: len(u.get("pokemon", [])), lambda u: f"{len(u.get('pokemon', []))} Pokémon"))
    em.set_footer(text="Updates every 10 minutes · /leaderboard for the full boards")
    em.timestamp = discord.utils.utcnow()
    return em


async def update(guild: discord.Guild) -> Optional[str]:
    """Post or refresh the board. Returns an error message, or None."""
    config = guild_config.get(guild.id)
    channel = guild.get_channel(config.get("leaderboard_channel") or 0)
    if channel is None:
        return "No leaderboard channel is set."
    embed = board_embed(guild)
    message_id = config.get("leaderboard_message")
    if message_id:
        try:
            await channel.get_partial_message(message_id).edit(embed=embed)
            return None
        except discord.NotFound:
            pass
        except discord.HTTPException as error:
            return f"I couldn't update the leaderboard in {channel.mention}: {error.text or error.status}"
    try:
        message = await channel.send(embed=embed)
    except discord.HTTPException:
        return f"I can't post in {channel.mention}. Check my permissions there."
    guild_config.update(guild.id, leaderboard_message=message.id)
    return None


async def update_loop(client: discord.Client) -> None:
    await client.wait_until_ready()
    while not client.is_closed():
        for guild in list(client.guilds):
            if guild_config.get(guild.id).get("leaderboard_channel"):
                try:
                    await update(guild)
                except Exception as error:  # one server's problem shouldn't stop the others
                    print(f"Leaderboard update failed in {guild.id}: {error!r}")
        await asyncio.sleep(UPDATE_EVERY)
