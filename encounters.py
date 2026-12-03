import random
from typing import Optional

import discord

from db import ITEMS

import battle
import battle_engine
import classes
import economy
import embeds
import guild_config
import users

"""
This module handles the behavior of the wild encounter system.
"""

FLEE_AFTER = 10 * 60  # seconds before an untouched wild Pokémon runs away


async def roll_possible_encounter(channel, probability):
    if random.random() <= probability:
        await new_encounter(channel)


def pick_spawn_channel(guild: discord.Guild, fallback):
    """A random configured spawn channel, or the fallback if none are set up."""
    if guild is None:
        return fallback
    config = guild_config.get(guild.id)
    channels = [guild.get_channel(cid) for cid in config.get("spawn_channels", [])]
    channels = [c for c in channels if c is not None]
    return random.choice(channels) if channels else fallback


class EncounterView(discord.ui.View):
    def __init__(self, mon: classes.Individual):
        super().__init__(timeout=FLEE_AFTER)
        self.mon = mon
        self.done = False
        self.message: Optional[discord.Message] = None

    async def _ready(self, interaction: discord.Interaction) -> bool:
        if self.done:
            await interaction.response.send_message("This Pokémon is gone!", ephemeral=True)
            return False
        users.register(interaction.user)
        users.mark_seen(interaction.user.id, [self.mon.species])
        return True

    @discord.ui.button(label="Battle", emoji="⚔️", style=discord.ButtonStyle.danger)
    async def fight(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._ready(interaction):
            return
        uid = interaction.user.id
        if battle.user_in_battle(uid):
            await interaction.response.send_message("Finish your current battle first (or `/forfeit`).", ephemeral=True)
            return
        party = users.get_party_members(uid)
        if not party:
            await interaction.response.send_message("Set up a party first with `/party add`!", ephemeral=True)
            return
        self.done = True
        self.stop()
        await interaction.response.edit_message(
            content=f"{interaction.user.mention} challenged the wild {self.mon.species.name}!", view=None)
        await battle.start_wild_battle(interaction.channel, uid, interaction.user.display_name, party, self.mon)

    async def _throw(self, interaction: discord.Interaction, ball: str):
        if not await self._ready(interaction):
            return
        uid = interaction.user.id
        ballname = ITEMS[ball]["name"]
        if not economy.user_spend_item(uid, ball):
            await interaction.response.send_message(
                f"You don't have any {ballname}s! Buy some with `/buy`.", ephemeral=True)
            return
        max_hp = self.mon.max_hp()
        shakes, caught = battle_engine.catch_attempt(
            self.mon.species.catch_rate, max_hp, max_hp, None, float(ITEMS[ball]["catch_rate"]))
        if caught:
            self.done = True
            self.stop()
            users.catch_pokemon(uid, self.mon, ball)
            shiny = " ✨" if self.mon.shiny else ""
            em = embeds.wild_encounter(self.mon)
            em.title = "CAUGHT!"
            em.description = (f"**{interaction.user.display_name}** caught **{self.mon.species.name}**{shiny} "
                              f"(Lv{self.mon.level}, {self.mon.nature}) with {'an' if ballname[0] in 'AEIOU' else 'a'} {ballname}!\n"
                              "It was registered in their Pokédex.")
            await interaction.response.edit_message(embed=em, view=None)
            return
        lines = ["Oh no! It broke free!", "Aww! It appeared to be caught!", "Aargh! Almost had it!", "Gah! It was so close, too!"]
        await interaction.response.send_message(
            f"{interaction.user.mention} threw a {ballname}! {'...' * shakes} {lines[min(3, shakes)]}\n"
            "*Tip: battle it to lower its HP or give it a status condition first.*"
        )

    @discord.ui.button(label="Poké Ball", emoji="🔴", style=discord.ButtonStyle.secondary)
    async def pokeball(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._throw(interaction, "pokeball")

    @discord.ui.button(label="Great Ball", emoji="🔵", style=discord.ButtonStyle.secondary)
    async def greatball(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._throw(interaction, "greatball")

    @discord.ui.button(label="Ultra Ball", emoji="🟡", style=discord.ButtonStyle.secondary)
    async def ultraball(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._throw(interaction, "ultraball")

    async def on_timeout(self) -> None:
        if self.done or not self.message:
            return
        self.done = True
        em = embeds.wild_encounter(self.mon)
        em.title = "IT GOT AWAY"
        em.description = f"The wild {self.mon.species.name} fled…"
        try:
            await self.message.edit(embed=em, view=None)
        except discord.HTTPException:
            pass


async def new_encounter(channel, mon: classes.Individual = None) -> discord.Message:
    mon = mon or classes.random_encounter()
    view = EncounterView(mon)
    message = await channel.send(embed=embeds.wild_encounter(mon), view=view)
    view.message = message
    return message
