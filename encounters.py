"""
Wild Pokémon encounters.

A wild Pokémon is a message with Battle / Poké Ball / Great Ball / Ultra
Ball buttons. It is saved to the database (persist.py), so the buttons keep
working after a restart, and it runs away after FLEE_AFTER seconds.

Wild Pokémon appear either on a timer (timed_loop, the default) or by chance
when someone chats (main.on_message), depending on the server's spawn rate.
"""
from __future__ import annotations

import asyncio
import random
import time
from typing import Dict, Optional

import discord

from db import ITEMS

import battle
import battle_engine
import classes
import db
import economy
import embeds
import guild_config
import persist
import spawns
import users
from views import ScopedView, ephemeral

FLEE_AFTER = 10 * 60  # seconds before an untouched wild Pokémon runs away
KIND = "encounter"

TIMED_TICK = 20  # seconds between checks of the timed spawner

LIVE: Dict[int, "EncounterView"] = {}       # message id -> view
_last_spawn: Dict[int, float] = {}          # guild id -> time of the last natural spawn
_next_timed: Dict[int, float] = {}          # guild id -> when the next timed spawn is due
_last_chat: Dict[int, int] = {}             # guild id -> channel id of the latest chat message


def pick_spawn_channel(guild: discord.Guild, fallback):
    """A random configured spawn channel, or the fallback if none are set up."""
    if guild is None:
        return fallback
    config = guild_config.get(guild.id)
    channels = [guild.get_channel(cid) for cid in config.get("spawn_channels", [])]
    channels = [c for c in channels if c is not None]
    return random.choice(channels) if channels else fallback


def note_chat(guild_id: Optional[int], channel_id: Optional[int]) -> None:
    """Remember where people last chatted: timed spawns go there if no spawn channels are set."""
    if guild_id is not None and channel_id is not None:
        _last_chat[guild_id] = channel_id


def _busy_channels() -> set:
    """Channels that still have a wild Pokémon waiting to be caught."""
    return {getattr(getattr(v.message, "channel", None), "id", None) for v in LIVE.values() if not v.done}


def _schedule_timed(guild_id: int, interval: int, now: float) -> None:
    _next_timed[guild_id] = now + interval * random.uniform(0.5, 1.5)


async def timed_spawn(guild: discord.Guild, now: Optional[float] = None):
    """Spawn a wild Pokémon in this server if its timed spawn is due. Returns the message, or None.

    The Pokémon goes to a random spawn channel that doesn't already have one waiting, so a quiet
    server doesn't fill up with Pokémon nobody is catching. With no spawn channels set, it goes to
    the channel people chatted in last.
    """
    now = time.time() if now is None else now
    interval = guild_config.timed_interval(guild.id)
    if not interval:
        _next_timed.pop(guild.id, None)
        return None
    due = _next_timed.get(guild.id)
    if due is None:  # just started, or timed spawns were just turned on
        _schedule_timed(guild.id, interval, now)
        return None
    if now < due or not cooldown_ready(guild.id, now):
        return None
    _schedule_timed(guild.id, interval, now)
    config = guild_config.get(guild.id)
    channels = [guild.get_channel(cid) for cid in config.get("spawn_channels", [])]
    if not config.get("spawn_channels"):
        channels = [guild.get_channel(_last_chat.get(guild.id) or 0)]
    busy = _busy_channels()
    channels = [c for c in channels if c is not None and c.id not in busy]
    if not channels:
        return None
    channel = random.choice(channels)
    mark_spawned(guild.id, now)
    with db.scoped(db.scope_for_guild(guild.id)):
        return await new_encounter(channel)


async def timed_loop(client: discord.Client) -> None:
    await client.wait_until_ready()
    while not client.is_closed():
        for guild in list(client.guilds):
            try:
                await timed_spawn(guild)
            except Exception as error:  # one server's problem shouldn't stop the others
                print(f"Timed spawn failed in {guild.id}: {error!r}")
        await asyncio.sleep(TIMED_TICK)


def cooldown_ready(guild_id: Optional[int], now: Optional[float] = None) -> bool:
    if guild_id is None:
        return True
    cooldown = int(guild_config.get(guild_id).get("spawn_cooldown", 0) or 0)
    now = time.time() if now is None else now
    return now - _last_spawn.get(guild_id, 0) >= cooldown


def mark_spawned(guild_id: Optional[int], now: Optional[float] = None) -> None:
    if guild_id is not None:
        _last_spawn[guild_id] = time.time() if now is None else now


class EncounterView(ScopedView):
    def __init__(self, spawn: spawns.Spawn, expires_at: Optional[float] = None, scope: str = ""):
        super().__init__(timeout=None)
        self.spawn = spawn
        self.mon = spawn.mon
        self.done = False
        self.message = None
        self.expires_at = expires_at or time.time() + FLEE_AFTER
        self.scope = scope

    # -------------------------------------------------------------- saving
    def state(self) -> dict:
        return {"mon": self.mon.to_dict(), "tier": self.spawn.tier, "biome": self.spawn.biome,
                "period": self.spawn.period, "expires_at": self.expires_at, "scope": self.scope}

    def save(self) -> None:
        if self.message is not None:
            persist.save(KIND, self.message.id, getattr(self.message.channel, "id", None), self.state())

    def finish(self) -> None:
        self.done = True
        self.stop()
        persist.untrack(self)
        if self.message is not None:
            LIVE.pop(self.message.id, None)
            persist.delete(KIND, self.message.id)

    def attach(self, message) -> None:
        self.message = message
        LIVE[message.id] = self
        persist.track(self)
        self.save()

    # ------------------------------------------------------------- buttons
    async def _ready(self, interaction: discord.Interaction) -> bool:
        if self.done:
            await ephemeral(interaction, "This Pokémon is gone!")
            return False
        users.mark_seen(interaction.user.id, [self.mon.species])
        return True

    @discord.ui.button(label="Battle", emoji="⚔️", style=discord.ButtonStyle.danger, custom_id="mew:wild:battle")
    async def fight(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._ready(interaction):
            return
        uid = interaction.user.id
        if battle.user_in_battle(uid):
            await ephemeral(interaction, "Finish your current battle first (or `/forfeit`).")
            return
        party = users.get_party_members(uid)
        if not party:
            await ephemeral(interaction, "Set up a party first with `/party add`!")
            return
        self.finish()
        await interaction.response.edit_message(
            content=f"{interaction.user.mention} challenged the wild {self.mon.species.name}!", view=None)
        await battle.start_wild_battle(interaction.channel, uid, interaction.user.display_name, party, self.mon)

    async def _throw(self, interaction: discord.Interaction, ball: str):
        if not await self._ready(interaction):
            return
        uid = interaction.user.id
        ballname = ITEMS[ball]["name"]
        if not economy.user_spend_item(uid, ball):
            await ephemeral(interaction, f"You don't have any {ballname}s! Buy some with `/buy`.")
            return
        max_hp = self.mon.max_hp()
        shakes, caught = battle_engine.catch_attempt(
            self.mon.species.catch_rate, max_hp, max_hp, None, float(ITEMS[ball]["catch_rate"]))
        if caught:
            self.finish()
            done = users.catch_pokemon(uid, self.mon, ball)
            shiny = " ✨" if self.mon.shiny else ""
            em = embeds.wild_encounter(self.mon, self.spawn)
            em.title = "CAUGHT!"
            article = "an" if ballname[0] in "AEIOU" else "a"
            lines = [f"**{interaction.user.display_name}** caught **{self.mon.species.name}**{shiny} "
                     f"(Lv{self.mon.level}, {self.mon.nature}) with {article} {ballname}!",
                     "It was registered in their Pokédex."]
            if self.mon.held_item and self.mon.held_item in ITEMS:
                lines.append(f"It was holding a **{ITEMS[self.mon.held_item]['name']}**!")
            lines += [f"🎯 Quest complete: {q} (`/quests`)" for q in done]
            em.description = "\n".join(lines)
            await interaction.response.edit_message(embed=em, view=None)
            return
        lines = ["Oh no! It broke free!", "Aww! It appeared to be caught!", "Aargh! Almost had it!",
                 "Gah! It was so close, too!"]
        await interaction.response.send_message(
            f"{interaction.user.mention} threw a {ballname}! {'...' * shakes} {lines[min(3, shakes)]}\n"
            "*Tip: battle it to lower its HP or give it a status condition first.*"
        )

    @discord.ui.button(label="Poké Ball", emoji="🔴", style=discord.ButtonStyle.secondary, custom_id="mew:wild:pokeball")
    async def pokeball(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._throw(interaction, "pokeball")

    @discord.ui.button(label="Great Ball", emoji="🔵", style=discord.ButtonStyle.secondary, custom_id="mew:wild:greatball")
    async def greatball(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._throw(interaction, "greatball")

    @discord.ui.button(label="Ultra Ball", emoji="🟡", style=discord.ButtonStyle.secondary, custom_id="mew:wild:ultraball")
    async def ultraball(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._throw(interaction, "ultraball")

    # -------------------------------------------------------------- expiry
    async def expire(self) -> None:
        if self.done:
            return
        self.finish()
        em = embeds.wild_encounter(self.mon, self.spawn)
        em.title = "IT GOT AWAY"
        em.description = f"The wild {self.mon.species.name} fled…"
        if self.message is not None:
            try:
                await self.message.edit(embed=em, view=None)
            except discord.HTTPException:
                pass


async def new_encounter(channel, mon: classes.Individual = None, spawn: spawns.Spawn = None,
                        ping: bool = True):
    """Post a wild Pokémon in `channel` and return the message."""
    guild = getattr(channel, "guild", None)
    guild_id = getattr(guild, "id", None)
    if spawn is None:
        spawn = spawns.spawn_for(mon, guild_id, channel.id) if mon else spawns.roll_for_channel(guild_id, channel.id)
    view = EncounterView(spawn, scope=db.current_scope())
    content = None
    allowed = discord.AllowedMentions.none()
    role_id = guild_config.get(guild_id).get("ping_role") if guild_id else None
    if ping and role_id and spawn.pings:
        what = "A shiny" if spawn.mon.shiny else f"A {spawns.TIER_LABELS[spawn.tier].lower()}"
        content = f"<@&{role_id}> {what} Pokémon appeared!"
        allowed = discord.AllowedMentions(roles=[discord.Object(id=role_id)])
    message = await channel.send(content, embed=embeds.wild_encounter(spawn.mon, spawn), view=view,
                                 allowed_mentions=allowed)
    view.attach(message)
    return message


@persist.restorer(KIND)
async def _restore(client, message_id: int, channel_id: Optional[int], state: dict) -> None:
    mon = classes.Individual.from_dict(state["mon"])
    spawn = spawns.Spawn(mon, state.get("tier", "common"), state.get("biome", "mixed"), state.get("period", ""))
    view = EncounterView(spawn, expires_at=state.get("expires_at"), scope=state.get("scope", ""))
    view.message = client.get_partial_messageable(channel_id).get_partial_message(message_id)
    client.add_view(view, message_id=message_id)
    LIVE[message_id] = view
    persist.track(view)  # already past its time? the sweeper makes it flee right away
