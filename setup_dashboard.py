"""
/setup: an in-Discord dashboard for server admins.

- Quick Setup creates a "Pokémon" category with #wild-pokemon, #battle-arena
  and #pokemon-center and wires them up.
- Dropdowns choose the spawn channels, the battle channel and the spawn rate.
- Test Spawn makes a wild Pokémon appear right away.
- Remove Channels deletes only the channels this bot created.
"""
from __future__ import annotations

from typing import List, Optional

import discord

import encounters
import guild_config

CATEGORY_NAME = "Pokémon"
CHANNELS = {
    "wild": ("wild-pokemon", "🌿 Wild Pokémon appear here as people chat. Battle them or throw a Poké Ball!"),
    "arena": ("battle-arena", "⚔️ Trainer battles happen here. Challenge someone with /battle."),
    "center": ("pokemon-center", "🏥 Use Mew's commands here: /dex, /summary, /party, /shop, /help…"),
}
REQUIRED_PERMS = {
    "view_channel": "View Channels",
    "send_messages": "Send Messages",
    "embed_links": "Embed Links",
    "read_message_history": "Read Message History",
}
SETUP_PERMS = {"manage_channels": "Manage Channels"}


def _mention(guild: discord.Guild, channel_id: Optional[int]) -> Optional[str]:
    if channel_id and guild.get_channel(channel_id):
        return f"<#{channel_id}>"
    return None


def _missing_perms(guild: discord.Guild, perms: dict) -> List[str]:
    me = guild.me
    if me is None:
        return []
    granted = me.guild_permissions
    if granted.administrator:
        return []
    return [label for attr, label in perms.items() if not getattr(granted, attr, False)]


def dashboard_embed(guild: discord.Guild, note: str = "") -> discord.Embed:
    config = guild_config.get(guild.id)
    em = discord.Embed(title=f"⚙️ Mew Setup — {guild.name}", color=0x5865F2)
    em.description = note or "Configure where Pokémon spawn and where battles happen. Changes save instantly."

    spawns = [m for m in (_mention(guild, cid) for cid in config.get("spawn_channels", [])) if m]
    em.add_field(
        name="🌿 Spawn channels",
        value=", ".join(spawns) if spawns else "*Not set:* Pokémon appear in whatever channel people are chatting in.",
        inline=False,
    )
    em.add_field(
        name="⚔️ Battle channel",
        value=_mention(guild, config.get("battle_channel")) or "*Not set:* battles appear where `/battle` is used.",
        inline=False,
    )
    em.add_field(name="🎲 Spawn rate", value=guild_config.SPAWN_RATE_LABELS.get(config.get("spawn_rate"), "Normal"))
    em.add_field(name="💰 BP per message", value=str(config.get("bp_per_message", 1)))

    missing = _missing_perms(guild, REQUIRED_PERMS)
    missing_setup = _missing_perms(guild, SETUP_PERMS)
    if missing or missing_setup:
        lines = []
        if missing:
            lines.append("❌ Mew needs: " + ", ".join(missing))
        if missing_setup:
            lines.append("⚠️ Quick Setup needs: " + ", ".join(missing_setup))
        em.add_field(name="Permissions", value="\n".join(lines), inline=False)
    else:
        em.add_field(name="Permissions", value="✅ Everything Mew needs is granted.", inline=False)
    em.set_footer(text="Only members with Manage Server can use this dashboard.")
    return em


def welcome_embed() -> discord.Embed:
    em = discord.Embed(
        title="Welcome to the Pokémon Center!",
        description=(
            "Wild Pokémon appear in the spawn channel as people chat, and chatting earns you **BP** to spend in the shop.\n\n"
            "**Getting started**\n"
            "1. `/profile` to make your trainer card (you get 5 Poké Balls)\n"
            "2. Catch a wild Pokémon with the ball buttons, or battle it first to weaken it\n"
            "3. `/party view` to see your team, `/summary` to check stats, IVs and nature\n"
            "4. `/battle @someone` to challenge another trainer\n"
            "5. `/dex` to track your Pokédex progress\n\n"
            "Type `/` to see every command, or use `/help`."
        ),
        color=0xE12005,
    )
    return em


class SetupDashboard(discord.ui.View):
    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=900)
        self.guild = guild
        config = guild_config.get(guild.id)

        spawn_defaults = [guild.get_channel(c) for c in config.get("spawn_channels", [])]
        spawn_select = discord.ui.ChannelSelect(
            placeholder="🌿 Choose spawn channels (up to 5)",
            channel_types=[discord.ChannelType.text],
            min_values=0,
            max_values=5,
            default_values=[c for c in spawn_defaults if c is not None],
            row=1,
        )
        spawn_select.callback = self._spawn_channels
        self.spawn_select = spawn_select
        self.add_item(spawn_select)

        battle_default = guild.get_channel(config.get("battle_channel") or 0)
        battle_select = discord.ui.ChannelSelect(
            placeholder="⚔️ Choose the battle channel",
            channel_types=[discord.ChannelType.text],
            min_values=0,
            max_values=1,
            default_values=[battle_default] if battle_default else [],
            row=2,
        )
        battle_select.callback = self._battle_channel
        self.battle_select = battle_select
        self.add_item(battle_select)

        rate_select = discord.ui.Select(
            placeholder="🎲 Spawn rate",
            options=[
                discord.SelectOption(label=label, value=key, default=key == config.get("spawn_rate"))
                for key, label in guild_config.SPAWN_RATE_LABELS.items()
            ],
            row=3,
        )
        rate_select.callback = self._spawn_rate
        self.rate_select = rate_select
        self.add_item(rate_select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        perms = getattr(interaction.user, "guild_permissions", None)
        if perms and (perms.manage_guild or perms.administrator):
            return True
        await interaction.response.send_message("You need the **Manage Server** permission to change Mew's setup.",
                                                ephemeral=True)
        return False

    async def _rerender(self, interaction: discord.Interaction, note: str = "") -> None:
        self.stop()
        view = SetupDashboard(self.guild)
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=dashboard_embed(self.guild, note), view=view)
        else:
            await interaction.response.edit_message(embed=dashboard_embed(self.guild, note), view=view)

    # Selects --------------------------------------------------------------
    async def _spawn_channels(self, interaction: discord.Interaction):
        ids = [c.id for c in self.spawn_select.values]
        guild_config.update(self.guild.id, spawn_channels=ids)
        await self._rerender(interaction, "✅ Spawn channels updated.")

    async def _battle_channel(self, interaction: discord.Interaction):
        values = self.battle_select.values
        guild_config.update(self.guild.id, battle_channel=values[0].id if values else None)
        await self._rerender(interaction, "✅ Battle channel updated.")

    async def _spawn_rate(self, interaction: discord.Interaction):
        guild_config.update(self.guild.id, spawn_rate=self.rate_select.values[0])
        await self._rerender(interaction, "✅ Spawn rate updated.")

    # Buttons --------------------------------------------------------------
    @discord.ui.button(label="Quick Setup", emoji="✨", style=discord.ButtonStyle.success, row=0)
    async def quick_setup(self, interaction: discord.Interaction, button: discord.ui.Button):
        missing = _missing_perms(self.guild, SETUP_PERMS)
        if missing:
            await interaction.response.send_message(
                "I need the **Manage Channels** permission to create channels. Give my role that permission and try again, "
                "or pick existing channels with the dropdowns.", ephemeral=True)
            return
        await interaction.response.defer()
        try:
            created = await quick_setup(self.guild, reason=f"Mew setup by {interaction.user}")
        except discord.Forbidden:
            await self._rerender(interaction, "❌ Discord refused to create the channels. Check my role's permissions.")
            return
        await self._rerender(interaction, "✅ Quick Setup done! " + created)

    @discord.ui.button(label="Test Spawn", emoji="🧪", style=discord.ButtonStyle.primary, row=0)
    async def test_spawn(self, interaction: discord.Interaction, button: discord.ui.Button):
        channel = encounters.pick_spawn_channel(self.guild, interaction.channel)
        await interaction.response.defer()
        try:
            message = await encounters.new_encounter(channel)
        except discord.Forbidden:
            await self._rerender(interaction, f"❌ I can't post in {channel.mention}. Check my permissions there.")
            return
        await self._rerender(interaction, f"🧪 A wild Pokémon appeared: {message.jump_url}")

    @discord.ui.button(label="Remove Mew Channels", emoji="🗑️", style=discord.ButtonStyle.danger, row=0)
    async def remove_channels(self, interaction: discord.Interaction, button: discord.ui.Button):
        config = guild_config.get(self.guild.id)
        existing = [self.guild.get_channel(c) for c in config.get("created_channels", [])]
        existing = [c for c in existing if c is not None]
        if not existing:
            await interaction.response.send_message("I haven't created any channels in this server.", ephemeral=True)
            return
        names = ", ".join(c.mention for c in existing)
        await interaction.response.send_message(
            f"This will **permanently delete** {names} and their messages. Are you sure?",
            view=ConfirmRemove(self), ephemeral=True)


class ConfirmRemove(discord.ui.View):
    def __init__(self, dashboard: SetupDashboard):
        super().__init__(timeout=60)
        self.dashboard = dashboard

    @discord.ui.button(label="Delete them", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = self.dashboard.guild
        await interaction.response.edit_message(content="Deleting…", view=None)
        removed = await remove_created_channels(guild, reason=f"Mew channels removed by {interaction.user}")
        await interaction.edit_original_response(content=f"🗑️ Removed {removed} channel(s).")

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="Nothing was deleted.", view=None)


async def quick_setup(guild: discord.Guild, reason: str = "Mew setup") -> str:
    """Create (or reuse) the Pokémon category and channels and save them in the config."""
    config = guild_config.get(guild.id)
    created_ids = list(config.get("created_channels", []))
    category = guild.get_channel(config.get("category_id") or 0)
    if not isinstance(category, discord.CategoryChannel):
        category = discord.utils.get(guild.categories, name=CATEGORY_NAME)
    if category is None:
        overwrites = {}
        if guild.me is not None:
            overwrites[guild.me] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True, embed_links=True, read_message_history=True)
        category = await guild.create_category(CATEGORY_NAME, overwrites=overwrites, reason=reason)
        created_ids.append(category.id)

    made: List[str] = []
    channels = {}
    for key, (name, topic) in CHANNELS.items():
        channel = discord.utils.get(category.text_channels, name=name)
        if channel is None:
            channel = await category.create_text_channel(name, topic=topic, reason=reason)
            created_ids.append(channel.id)
            made.append(channel.mention)
            if key == "center":
                try:
                    await channel.send(embed=welcome_embed())
                except discord.HTTPException:
                    pass
        channels[key] = channel

    guild_config.update(
        guild.id,
        category_id=category.id,
        spawn_channels=[channels["wild"].id],
        battle_channel=channels["arena"].id,
        created_channels=list(dict.fromkeys(created_ids)),
    )
    if made:
        return "Created " + ", ".join(made) + "."
    return "All channels already existed, so I just linked them up."


async def remove_created_channels(guild: discord.Guild, reason: str = "Mew cleanup") -> int:
    """Delete only the channels Quick Setup created. Returns how many were deleted."""
    config = guild_config.get(guild.id)
    created = list(config.get("created_channels", []))
    targets = [guild.get_channel(c) for c in created]
    # Text channels first, then the category.
    targets = sorted([c for c in targets if c is not None], key=lambda c: isinstance(c, discord.CategoryChannel))
    deleted = set()
    for channel in targets:
        if isinstance(channel, discord.CategoryChannel) and any(ch.id not in deleted for ch in channel.channels):
            continue  # someone put their own channels in it; leave it alone
        try:
            await channel.delete(reason=reason)
            deleted.add(channel.id)
        except discord.HTTPException:
            pass
    battle_channel = config.get("battle_channel")
    guild_config.update(
        guild.id,
        created_channels=[c for c in created if c not in deleted and guild.get_channel(c) is not None],
        spawn_channels=[c for c in config.get("spawn_channels", []) if c not in deleted],
        battle_channel=None if battle_channel in deleted else battle_channel,
        category_id=None if config.get("category_id") in deleted else config.get("category_id"),
    )
    return len(deleted)
