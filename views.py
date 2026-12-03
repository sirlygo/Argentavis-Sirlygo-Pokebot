"""
Base classes for every button view and modal the bot uses.

Before any button callback runs, ScopedView picks the right set of player
profiles for the server the click came from (shared or per-server, see
db.py) and makes sure the player has a profile. Subclasses put their own
checks in `check()` instead of overriding interaction_check.
"""
from __future__ import annotations

import discord

import db
import users


def prepare(interaction: discord.Interaction) -> None:
    db.use_guild(interaction.guild_id)
    if not getattr(interaction.user, "bot", False):
        users.register(interaction.user)


class ScopedView(discord.ui.View):
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        prepare(interaction)
        return await self.check(interaction)

    async def check(self, interaction: discord.Interaction) -> bool:
        return True


class ScopedModal(discord.ui.Modal):
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        prepare(interaction)
        return True


async def ephemeral(interaction: discord.Interaction, content: str = None, **kwargs) -> None:
    """Reply privately, whether or not the interaction was already answered."""
    if interaction.response.is_done():
        await interaction.followup.send(content, ephemeral=True, **kwargs)
    else:
        await interaction.response.send_message(content, ephemeral=True, **kwargs)
