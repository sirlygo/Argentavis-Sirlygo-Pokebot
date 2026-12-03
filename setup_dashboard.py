"""
/setup: an in-Discord dashboard for server admins.

Pages:
- Channels: Quick Setup creates a "Pokémon" category with #wild-pokemon,
  #battle-arena and #pokemon-center and wires them up; dropdowns choose the
  spawn and battle channels; Test Spawn; Remove Channels deletes only the
  channels this bot created.
- Spawns: spawn rate, cooldown, a role to ping for rare spawns, timezone for
  day/night spawns.
- Biomes: a biome per spawn channel (see spawns.py).
- Rewards & Profiles: BP per message, shared or per-server profiles.
"""
from __future__ import annotations

from typing import List, Optional

import discord

import encounters
import guild_config
import spawns
from views import ScopedView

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


PAGES = {
    "channels": ("Channels", "📺"),
    "spawns": ("Spawns", "🌿"),
    "biomes": ("Biomes", "🗺️"),
    "rewards": ("Rewards & Profiles", "🎁"),
}
PAGE_HELP = {
    "channels": "Pick where wild Pokémon spawn and where battles happen, or press **Quick Setup** to create channels.",
    "spawns": "How often Pokémon appear, the minimum gap between spawns, who gets pinged for rare ones, "
              "and your timezone for day/night spawns.",
    "biomes": "Give each spawn channel a biome: matching types appear much more often there.",
    "rewards": "BP earned per message, and whether this server shares profiles with other servers.",
}


def dashboard_embed(guild: discord.Guild, note: str = "", page: str = "channels") -> discord.Embed:
    config = guild_config.get(guild.id)
    label, emoji = PAGES.get(page, PAGES["channels"])
    em = discord.Embed(title=f"⚙️ Mew Setup — {guild.name}", color=0x5865F2)
    em.description = (note + "\n\n" if note else "") + f"{emoji} **{label}:** {PAGE_HELP.get(page, '')}"

    spawn_ids = config.get("spawn_channels", [])
    spawns_text = []
    for cid in spawn_ids:
        mention = _mention(guild, cid)
        if mention:
            biome = spawns.BIOMES.get(config.get("channel_biomes", {}).get(str(cid), "mixed"), spawns.BIOMES["mixed"])
            spawns_text.append(f"{mention} {biome[1]} {biome[0]}")
    em.add_field(
        name="🌿 Spawn channels",
        value="\n".join(spawns_text) if spawns_text else "*Not set:* Pokémon appear in whatever channel people are chatting in.",
        inline=False,
    )
    em.add_field(
        name="⚔️ Battle channel",
        value=_mention(guild, config.get("battle_channel")) or "*Not set:* battles appear where `/battle` is used.",
        inline=False,
    )
    em.add_field(name="🎲 Spawn rate", value=guild_config.SPAWN_RATE_LABELS.get(config.get("spawn_rate"), "Normal"))
    em.add_field(name="⏱️ Cooldown", value=guild_config.SPAWN_COOLDOWNS.get(config.get("spawn_cooldown", 0), "Custom"))
    role = config.get("ping_role")
    em.add_field(name="📣 Rare spawn ping", value=f"<@&{role}>" if role else "Off")
    tod = f"{config.get('timezone', 'UTC')}" if config.get("time_of_day", True) else "Off"
    em.add_field(name="🌙 Day/night spawns", value=tod)
    em.add_field(name="💰 BP per message", value=str(config.get("bp_per_message", 1)))
    em.add_field(name="👤 Profiles", value="Separate for this server" if config.get("separate_profiles")
                 else "Shared with other servers")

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
    em.set_footer(text="Only members with Manage Server can use this dashboard. Changes save instantly.")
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


class SetupDashboard(ScopedView):
    def __init__(self, guild: discord.Guild, page: str = "channels", biome_channel: Optional[int] = None):
        super().__init__(timeout=900)
        self.guild = guild
        self.page = page if page in PAGES else "channels"
        self.biome_channel = biome_channel
        config = guild_config.get(guild.id)

        for key, (label, emoji) in PAGES.items():
            button = discord.ui.Button(label=label, emoji=emoji, row=0,
                                       style=discord.ButtonStyle.primary if key == self.page else discord.ButtonStyle.secondary,
                                       disabled=key == self.page)
            button.callback = self._goto(key)
            self.add_item(button)
        getattr(self, f"_build_{self.page}")(config)

    # Pages ----------------------------------------------------------------
    def _build_channels(self, config: dict) -> None:
        guild = self.guild
        spawn_defaults = [guild.get_channel(c) for c in config.get("spawn_channels", [])]
        self.spawn_select = discord.ui.ChannelSelect(
            placeholder="🌿 Choose spawn channels (up to 5)", channel_types=[discord.ChannelType.text],
            min_values=0, max_values=5, default_values=[c for c in spawn_defaults if c is not None], row=1)
        self.spawn_select.callback = self._spawn_channels
        self.add_item(self.spawn_select)

        battle_default = guild.get_channel(config.get("battle_channel") or 0)
        self.battle_select = discord.ui.ChannelSelect(
            placeholder="⚔️ Choose the battle channel", channel_types=[discord.ChannelType.text],
            min_values=0, max_values=1, default_values=[battle_default] if battle_default else [], row=2)
        self.battle_select.callback = self._battle_channel
        self.add_item(self.battle_select)

        for label, emoji, style, handler in (
            ("Quick Setup", "✨", discord.ButtonStyle.success, self.quick_setup),
            ("Test Spawn", "🧪", discord.ButtonStyle.primary, self.test_spawn),
            ("Remove Mew Channels", "🗑️", discord.ButtonStyle.danger, self.remove_channels),
        ):
            button = discord.ui.Button(label=label, emoji=emoji, style=style, row=3)
            button.callback = handler
            self.add_item(button)

    def _build_spawns(self, config: dict) -> None:
        self.rate_select = discord.ui.Select(
            placeholder="🎲 Spawn rate", row=1,
            options=[discord.SelectOption(label=label, value=key, default=key == config.get("spawn_rate"))
                     for key, label in guild_config.SPAWN_RATE_LABELS.items()])
        self.rate_select.callback = self._spawn_rate
        self.add_item(self.rate_select)

        self.cooldown_select = discord.ui.Select(
            placeholder="⏱️ Minimum time between spawns", row=2,
            options=[discord.SelectOption(label=f"Cooldown: {label}", value=str(secs),
                                          default=secs == config.get("spawn_cooldown", 0))
                     for secs, label in guild_config.SPAWN_COOLDOWNS.items()])
        self.cooldown_select.callback = self._cooldown
        self.add_item(self.cooldown_select)

        role_id = config.get("ping_role")
        self.role_select = discord.ui.RoleSelect(
            placeholder="📣 Role to ping for shiny & legendary spawns (clear to turn off)", min_values=0,
            max_values=1, default_values=[discord.Object(id=role_id, type=discord.Role)] if role_id else [], row=3)
        self.role_select.callback = self._ping_role
        self.add_item(self.role_select)

        current = config.get("timezone", "UTC") if config.get("time_of_day", True) else "off"
        options = [discord.SelectOption(label="Day/night spawns off", value="off", emoji="⛔", default=current == "off")]
        options += [discord.SelectOption(label=f"Timezone: {tz.replace('_', ' ')}", value=tz, emoji="🌙",
                                         default=tz == current) for tz in spawns.TIMEZONES]
        self.tz_select = discord.ui.Select(placeholder="🌙 Timezone for day/night spawns", options=options[:25], row=4)
        self.tz_select.callback = self._timezone
        self.add_item(self.tz_select)

    def _build_biomes(self, config: dict) -> None:
        channels = [self.guild.get_channel(c) for c in config.get("spawn_channels", [])]
        channels = [c for c in channels if c is not None]
        if not channels:
            select = discord.ui.Select(placeholder="Set spawn channels on the Channels page first", row=1,
                                       options=[discord.SelectOption(label="No spawn channels", value="none")],
                                       disabled=True)
            self.add_item(select)
            return
        if self.biome_channel not in [c.id for c in channels]:
            self.biome_channel = channels[0].id
        biomes = config.get("channel_biomes", {})
        self.channel_pick = discord.ui.Select(
            placeholder="Spawn channel to change", row=1,
            options=[discord.SelectOption(
                label=f"#{c.name}"[:100], value=str(c.id), default=c.id == self.biome_channel,
                description=f"Biome: {spawns.BIOMES.get(biomes.get(str(c.id), 'mixed'), spawns.BIOMES['mixed'])[0]}")
                for c in channels])
        self.channel_pick.callback = self._pick_biome_channel
        self.add_item(self.channel_pick)
        current = biomes.get(str(self.biome_channel), "mixed")
        self.biome_select = discord.ui.Select(
            placeholder="Biome", row=2,
            options=[discord.SelectOption(label=label, value=key, emoji=emoji, default=key == current,
                                          description=("Favours " + ", ".join(types))[:100] if types else
                                          "Any Pokémon can appear")
                     for key, (label, emoji, types) in spawns.BIOMES.items()])
        self.biome_select.callback = self._set_biome
        self.add_item(self.biome_select)

    def _build_rewards(self, config: dict) -> None:
        self.bp_select = discord.ui.Select(
            placeholder="💰 BP per message", row=1,
            options=[discord.SelectOption(label=f"{n} BP per message" if n else "No BP from chatting", value=str(n),
                                          default=n == config.get("bp_per_message", 1))
                     for n in guild_config.BP_PER_MESSAGE])
        self.bp_select.callback = self._bp_per_message
        self.add_item(self.bp_select)
        separate = bool(config.get("separate_profiles"))
        self.profile_select = discord.ui.Select(
            placeholder="👤 Profiles", row=2,
            options=[
                discord.SelectOption(label="Shared profiles", value="shared", default=not separate,
                                     description="Players keep the same Pokémon and BP in every server with Mew"),
                discord.SelectOption(label="Separate profiles for this server", value="separate", default=separate,
                                     description="Everyone starts fresh here; admins can give BP and items"),
            ])
        self.profile_select.callback = self._profiles
        self.add_item(self.profile_select)

    # Plumbing -------------------------------------------------------------
    async def check(self, interaction: discord.Interaction) -> bool:
        perms = getattr(interaction.user, "guild_permissions", None)
        if perms and (perms.manage_guild or perms.administrator):
            return True
        await interaction.response.send_message("You need the **Manage Server** permission to change Mew's setup.",
                                                ephemeral=True)
        return False

    def _goto(self, page: str):
        async def callback(interaction: discord.Interaction):
            await self._rerender(interaction, page=page)
        return callback

    async def _rerender(self, interaction: discord.Interaction, note: str = "", page: Optional[str] = None) -> None:
        self.stop()
        page = page or self.page
        view = SetupDashboard(self.guild, page, self.biome_channel)
        embed = dashboard_embed(self.guild, note, page)
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=embed, view=view)
        else:
            await interaction.response.edit_message(embed=embed, view=view)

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

    async def _cooldown(self, interaction: discord.Interaction):
        guild_config.update(self.guild.id, spawn_cooldown=int(self.cooldown_select.values[0]))
        await self._rerender(interaction, "✅ Spawn cooldown updated.")

    async def _ping_role(self, interaction: discord.Interaction):
        values = self.role_select.values
        role = values[0] if values else None
        if role is not None and (role.is_default() if hasattr(role, "is_default") else False):
            await self._rerender(interaction, "❌ Pick a specific role rather than @everyone.")
            return
        guild_config.update(self.guild.id, ping_role=role.id if role else None)
        note = f"✅ {role.mention} will be pinged for shiny, very rare and legendary spawns." if role else \
            "✅ Rare spawn pings turned off."
        if role is not None and not getattr(role, "mentionable", True):
            note += "\n⚠️ That role isn't mentionable: turn on *Allow anyone to @mention this role* or give Mew " \
                    "the Mention Everyone permission."
        await self._rerender(interaction, note)

    async def _timezone(self, interaction: discord.Interaction):
        value = self.tz_select.values[0]
        if value == "off":
            guild_config.update(self.guild.id, time_of_day=False)
            await self._rerender(interaction, "✅ Day/night spawns turned off.")
            return
        guild_config.update(self.guild.id, time_of_day=True, timezone=value)
        period = spawns.guild_period(self.guild.id)
        await self._rerender(interaction, f"✅ Timezone set to {value}. It's currently "
                                          f"{spawns.PERIODS[period][1]} {spawns.PERIODS[period][0].lower()} there.")

    async def _pick_biome_channel(self, interaction: discord.Interaction):
        self.biome_channel = int(self.channel_pick.values[0])
        await self._rerender(interaction)

    async def _set_biome(self, interaction: discord.Interaction):
        config = guild_config.get(self.guild.id)
        biomes = dict(config.get("channel_biomes", {}))
        biomes[str(self.biome_channel)] = self.biome_select.values[0]
        guild_config.update(self.guild.id, channel_biomes=biomes)
        label, emoji, _ = spawns.BIOMES[self.biome_select.values[0]]
        await self._rerender(interaction, f"✅ <#{self.biome_channel}> is now {emoji} {label}.")

    async def _bp_per_message(self, interaction: discord.Interaction):
        guild_config.update(self.guild.id, bp_per_message=int(self.bp_select.values[0]))
        await self._rerender(interaction, "✅ BP per message updated.")

    async def _profiles(self, interaction: discord.Interaction):
        separate = self.profile_select.values[0] == "separate"
        guild_config.update(self.guild.id, separate_profiles=separate)
        if separate:
            note = ("✅ This server now has **separate profiles**. Everyone starts fresh here; their profiles in other "
                    "servers are untouched. Members with Manage Server can use `/admin givebp`, `giveitem` and "
                    "`givepokemon` here.")
        else:
            note = ("✅ This server now uses **shared profiles** again. Separate profiles made here are kept, "
                    "in case you switch back.")
        await self._rerender(interaction, note)

    # Buttons --------------------------------------------------------------
    async def quick_setup(self, interaction: discord.Interaction):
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

    async def test_spawn(self, interaction: discord.Interaction):
        channel = encounters.pick_spawn_channel(self.guild, interaction.channel)
        await interaction.response.defer()
        try:
            message = await encounters.new_encounter(channel, ping=False)
        except discord.Forbidden:
            await self._rerender(interaction, f"❌ I can't post in {channel.mention}. Check my permissions there.")
            return
        await self._rerender(interaction, f"🧪 A wild Pokémon appeared: {message.jump_url}")

    async def remove_channels(self, interaction: discord.Interaction):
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


class ConfirmRemove(ScopedView):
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
