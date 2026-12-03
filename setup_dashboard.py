"""
/setup: an in-Discord dashboard for server admins.

- Quick Setup opens a preview: pick a category (or make a new one), optionally
  reuse an existing channel for wild spawns, edit the names, then create.
- Channels are named in the fancy style, e.g. 🌿〢ᴡɪʟᴅ-ᴘᴏᴋᴇᴍᴏɴ.
- Dropdowns choose the spawn channels, the battle channel and the spawn rate.
- Test Spawn, Post Guide and BP per message round out the dashboard.
- Remove Channels deletes only the channels this bot created.
"""
from __future__ import annotations

import unicodedata
from typing import Dict, List, Optional, Tuple

import discord

import encounters
import guild_config

# Default names as typed by a person; style_channel/style_category make them fancy.
DEFAULT_NAMES = {
    "category": "pokemon",
    "wild": "🌿 wild-pokemon",
    "arena": "⚔️ battle-arena",
    "center": "🏥 pokemon-center",
}
CHANNELS = {
    "wild": "🌿 Wild Pokémon appear here as people chat. Battle them or throw a Poké Ball!",
    "arena": "⚔️ Trainer battles happen here. Challenge someone with /battle.",
    "center": "🏥 Use Mew's commands here: /dex, /summary, /party, /shop, /help…",
}
SEPARATOR = "〢"
SMALL_CAPS = str.maketrans("abcdefghijklmnopqrstuvwxyz", "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ")
REQUIRED_PERMS = {
    "view_channel": "View Channels",
    "send_messages": "Send Messages",
    "embed_links": "Embed Links",
    "attach_files": "Attach Files",
    "read_message_history": "Read Message History",
}
SETUP_PERMS = {"manage_channels": "Manage Channels"}
MAX_BP = 100


# Naming --------------------------------------------------------------------
def _split_name(text: str) -> Tuple[str, str]:
    """Split "🌿 wild pokemon" into ("🌿", "wild pokemon")."""
    text = text.strip()
    if SEPARATOR in text:
        prefix, rest = text.split(SEPARATOR, 1)
        return prefix.strip(), rest.strip()
    for i, char in enumerate(text):
        if unicodedata.normalize("NFKD", char)[0].isascii() and char.isalnum():
            return text[:i].strip(" -|"), text[i:]
    return "", text


def _plain(text: str) -> str:
    """Lowercase with accents removed, so "Pokémon" styles the same as "pokemon"."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def style_channel(text: str, default_emoji: str = "🌴") -> str:
    emoji, words = _split_name(text)
    slug = "-".join(_plain(words).split()).translate(SMALL_CAPS)
    return f"{emoji or default_emoji}{SEPARATOR}{slug}"[:100]


def style_category(text: str) -> str:
    if "✦" in text:
        return text.strip()[:100]
    bold = "".join(chr(0x1D400 + ord(c) - ord("A")) if "A" <= c <= "Z" else c
                   for c in " ".join(_plain(text).replace("-", " ").split()).upper())
    return f"✦▬▬ ☆ {bold} ☆▬▬✦"[:100]


def saved_names(guild_id: int) -> Dict[str, str]:
    names = dict(DEFAULT_NAMES)
    names.update(guild_config.get(guild_id).get("names") or {})
    return names


def styled_names(names: Dict[str, str]) -> Dict[str, str]:
    return {
        "category": style_category(names["category"]),
        **{key: style_channel(names[key], _split_name(DEFAULT_NAMES[key])[0]) for key in CHANNELS},
    }


# Helpers -------------------------------------------------------------------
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


def _blocked_channels(guild: discord.Guild) -> List[str]:
    """Configured channels where Mew can't actually post."""
    me = guild.me
    if me is None:
        return []
    config = guild_config.get(guild.id)
    ids = list(config.get("spawn_channels", [])) + [config.get("battle_channel")]
    blocked = []
    for channel_id in dict.fromkeys(i for i in ids if i):
        channel = guild.get_channel(channel_id)
        if channel is None:
            continue
        perms = channel.permissions_for(me)
        missing = [label for attr, label in REQUIRED_PERMS.items() if not getattr(perms, attr, False)]
        if missing:
            blocked.append(f"{channel.mention}: {', '.join(missing)}")
    return blocked


def dashboard_embed(guild: discord.Guild, note: str = "") -> discord.Embed:
    config = guild_config.get(guild.id)
    spawns = [m for m in (_mention(guild, cid) for cid in config.get("spawn_channels", [])) if m]
    arena = _mention(guild, config.get("battle_channel"))
    rate = config.get("spawn_rate", "normal")
    missing = _missing_perms(guild, REQUIRED_PERMS)
    missing_setup = _missing_perms(guild, SETUP_PERMS)
    blocked = _blocked_channels(guild)

    ready = bool(spawns) and bool(arena) and rate != "off" and not missing and not blocked
    em = discord.Embed(title=f"⚙️ Mew Setup — {guild.name}", color=0x57F287 if ready else 0x5865F2)
    status = "✅ **Everything is ready.**" if ready else (
        "**New here?** Press **✨ Quick Setup** to preview and create the channels, "
        "or pick your own with the dropdowns.")
    em.description = (f"{note}\n\n" if note else "") + status

    def line(done: bool, title: str, value: str) -> str:
        return f"{'✅' if done else '➖'} **{title}** — {value}"

    em.add_field(name="Checklist", inline=False, value="\n".join([
        line(bool(spawns), "Spawn channels", ", ".join(spawns) if spawns else "anywhere people chat"),
        line(bool(arena), "Battle channel", arena or "wherever `/battle` is used"),
        line(rate != "off", "Spawn rate", guild_config.SPAWN_RATE_LABELS.get(rate, "Normal")),
        line(True, "BP per message", str(config.get("bp_per_message", 1))),
    ]))

    problems = []
    if missing:
        problems.append("❌ Mew needs: " + ", ".join(missing))
    if missing_setup:
        problems.append("⚠️ Quick Setup needs: " + ", ".join(missing_setup))
    problems += [f"❌ Can't post in {entry}" for entry in blocked]
    em.add_field(name="Permissions", inline=False,
                 value="\n".join(problems)[:1024] if problems else "✅ Everything Mew needs is granted.")
    em.set_footer(text="Changes save instantly. Only members with Manage Server can use this.")
    return em


def welcome_embed(channels: Optional[Dict[str, str]] = None) -> discord.Embed:
    channels = channels or {}
    spawn = channels.get("wild", "the spawn channel")
    arena = f" in {channels['arena']}" if "arena" in channels else ""
    em = discord.Embed(
        title="🌴 Welcome to your Pokémon adventure!",
        description=(
            f"Wild Pokémon appear in {spawn} as people chat, and chatting earns you **BP** to spend in the shop.\n\n"
            "**Getting started**\n"
            "1. `/profile` to make your trainer card (you get 5 Poké Balls)\n"
            "2. Catch a wild Pokémon with the ball buttons, or battle it first to weaken it\n"
            "3. `/party view` to see your team, `/summary` to check stats, IVs and nature\n"
            f"4. `/battle @someone` to challenge another trainer{arena}\n"
            "5. `/dex` to track your Pokédex progress\n\n"
            "Type `/` to see every command, or use `/help`."
        ),
        color=0xE12005,
    )
    return em


# Views ---------------------------------------------------------------------
class AdminView(discord.ui.View):
    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=900)
        self.guild = guild

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        perms = getattr(interaction.user, "guild_permissions", None)
        if perms and (perms.manage_guild or perms.administrator):
            return True
        await interaction.response.send_message("You need the **Manage Server** permission to change Mew's setup.",
                                                ephemeral=True)
        return False

    async def show(self, interaction: discord.Interaction, embed: discord.Embed, view: discord.ui.View) -> None:
        self.stop()
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=embed, view=view)
        else:
            await interaction.response.edit_message(embed=embed, view=view)

    async def show_dashboard(self, interaction: discord.Interaction, note: str = "") -> None:
        await self.show(interaction, dashboard_embed(self.guild, note), SetupDashboard(self.guild))


class SetupDashboard(AdminView):
    def __init__(self, guild: discord.Guild):
        super().__init__(guild)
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

    # Selects --------------------------------------------------------------
    async def _spawn_channels(self, interaction: discord.Interaction):
        ids = [c.id for c in self.spawn_select.values]
        guild_config.update(self.guild.id, spawn_channels=ids)
        await self.show_dashboard(interaction, "✅ Spawn channels updated.")

    async def _battle_channel(self, interaction: discord.Interaction):
        values = self.battle_select.values
        guild_config.update(self.guild.id, battle_channel=values[0].id if values else None)
        await self.show_dashboard(interaction, "✅ Battle channel updated.")

    async def _spawn_rate(self, interaction: discord.Interaction):
        guild_config.update(self.guild.id, spawn_rate=self.rate_select.values[0])
        await self.show_dashboard(interaction, "✅ Spawn rate updated.")

    # Buttons --------------------------------------------------------------
    @discord.ui.button(label="Quick Setup", emoji="✨", style=discord.ButtonStyle.success, row=0)
    async def quick_setup_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if _missing_perms(self.guild, SETUP_PERMS):
            await interaction.response.send_message(
                "I need the **Manage Channels** permission to create channels. Give my role that permission and try again, "
                "or pick existing channels with the dropdowns.", ephemeral=True)
            return
        config = guild_config.get(self.guild.id)
        category_id = config.get("category_id")
        if category_id in config.get("created_channels", []):
            category_id = None  # Mew's own category is the default
        wizard = QuickSetupView(self.guild, category_id=category_id)
        await self.show(interaction, wizard.preview(), wizard)

    @discord.ui.button(label="Test Spawn", emoji="🧪", style=discord.ButtonStyle.primary, row=0)
    async def test_spawn(self, interaction: discord.Interaction, button: discord.ui.Button):
        channel = encounters.pick_spawn_channel(self.guild, interaction.channel)
        await interaction.response.defer()
        try:
            message = await encounters.new_encounter(channel)
        except discord.HTTPException:
            await self.show_dashboard(interaction, f"❌ I can't post in {channel.mention}. Check my permissions there.")
            return
        await self.show_dashboard(interaction, f"🧪 A wild Pokémon appeared: {message.jump_url}")

    @discord.ui.button(label="Post Guide", emoji="📘", style=discord.ButtonStyle.secondary, row=0)
    async def post_guide(self, interaction: discord.Interaction, button: discord.ui.Button):
        config = guild_config.get(self.guild.id)
        ids = config.get("channel_ids") or {}
        channel = self.guild.get_channel(ids.get("center") or 0) or interaction.channel
        links = {}
        spawns = [m for m in (_mention(self.guild, c) for c in config.get("spawn_channels", [])) if m]
        if spawns:
            links["wild"] = ", ".join(spawns)
        arena = _mention(self.guild, config.get("battle_channel"))
        if arena:
            links["arena"] = arena
        await interaction.response.defer()
        try:
            message = await channel.send(embed=welcome_embed(links))
        except discord.HTTPException:
            await self.show_dashboard(interaction, f"❌ I can't post in {channel.mention}. Check my permissions there.")
            return
        await self.show_dashboard(interaction, f"📘 Guide posted: {message.jump_url}")

    @discord.ui.button(label="BP", emoji="💰", style=discord.ButtonStyle.secondary, row=0)
    async def bp(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(BPModal(self))

    @discord.ui.button(label="Remove", emoji="🗑️", style=discord.ButtonStyle.danger, row=0)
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


class BPModal(discord.ui.Modal, title="BP per chat message"):
    def __init__(self, dashboard: SetupDashboard):
        super().__init__(timeout=300)
        self.dashboard = dashboard
        self.amount = discord.ui.TextInput(
            label=f"BP earned per message (0-{MAX_BP})",
            default=str(guild_config.get(dashboard.guild.id).get("bp_per_message", 1)),
            max_length=3,
        )
        self.add_item(self.amount)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        text = self.amount.value.strip()
        if not (text.isascii() and text.isdigit() and int(text) <= MAX_BP):
            await interaction.response.send_message(f"Enter a whole number from 0 to {MAX_BP}.", ephemeral=True)
            return
        guild_config.update(self.dashboard.guild.id, bp_per_message=int(text))
        await self.dashboard.show_dashboard(interaction, "✅ BP per message updated.")


class QuickSetupView(AdminView):
    """Preview of what Quick Setup will create, with options, before anything changes."""

    def __init__(self, guild: discord.Guild, category_id: Optional[int] = None, wild_id: Optional[int] = None):
        super().__init__(guild)
        self.category_id = category_id
        self.wild_id = wild_id

        category = guild.get_channel(category_id or 0)
        category_select = discord.ui.ChannelSelect(
            placeholder="📁 Put them in an existing category (optional)",
            channel_types=[discord.ChannelType.category],
            min_values=0,
            max_values=1,
            default_values=[category] if category else [],
            row=0,
        )
        category_select.callback = self._category
        self.category_select = category_select
        self.add_item(category_select)

        wild = guild.get_channel(wild_id or 0)
        wild_select = discord.ui.ChannelSelect(
            placeholder="🌿 Use an existing channel for wild spawns (optional)",
            channel_types=[discord.ChannelType.text],
            min_values=0,
            max_values=1,
            default_values=[wild] if wild else [],
            row=1,
        )
        wild_select.callback = self._wild
        self.wild_select = wild_select
        self.add_item(wild_select)

    def preview(self, note: str = "") -> discord.Embed:
        names = styled_names(saved_names(self.guild.id))
        category = self.guild.get_channel(self.category_id or 0)
        wild = self.guild.get_channel(self.wild_id or 0)
        em = discord.Embed(title="✨ Quick Setup — preview", color=0xFEE75C)
        lines = [f"📁 **{category.name}** *(existing)*" if category else f"📁 **{names['category']}**"]
        lines.append(f"┣ {wild.mention} *(existing, wild spawns)*" if wild else f"┣ **{names['wild']}** *(wild spawns)*")
        lines.append(f"┣ **{names['arena']}** *(trainer battles)*")
        lines.append(f"┗ **{names['center']}** *(commands + guide)*")
        em.description = ((f"{note}\n\n" if note else "") + "\n".join(lines)
                          + "\n\nNothing changes until you press **Create**.")
        return em

    async def _again(self, interaction: discord.Interaction, note: str = "") -> None:
        view = QuickSetupView(self.guild, self.category_id, self.wild_id)
        await self.show(interaction, view.preview(note), view)

    async def _category(self, interaction: discord.Interaction):
        values = self.category_select.values
        self.category_id = values[0].id if values else None
        await self._again(interaction)

    async def _wild(self, interaction: discord.Interaction):
        values = self.wild_select.values
        self.wild_id = values[0].id if values else None
        await self._again(interaction)

    @discord.ui.button(label="Create", emoji="✅", style=discord.ButtonStyle.success, row=2)
    async def create(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        try:
            result = await quick_setup(self.guild, reason=f"Mew setup by {interaction.user}",
                                       category_id=self.category_id, wild_id=self.wild_id)
        except discord.Forbidden:
            await self._again(interaction, "❌ Discord refused. Check my role's permissions (and that category's).")
            return
        except discord.HTTPException as error:
            await self._again(interaction, f"❌ Discord couldn't finish setup: {error.text or error.status}")
            return
        await self.show_dashboard(interaction, "✅ Quick Setup done! " + result)

    @discord.ui.button(label="Edit Names", emoji="✏️", style=discord.ButtonStyle.primary, row=2)
    async def edit_names(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(NamesModal(self))

    @discord.ui.button(label="Back", style=discord.ButtonStyle.secondary, row=2)
    async def back(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.show_dashboard(interaction)


class NamesModal(discord.ui.Modal, title="Channel names"):
    LABELS = {
        "category": "Category",
        "wild": "Wild spawns (emoji then name)",
        "arena": "Battles (emoji then name)",
        "center": "Commands (emoji then name)",
    }

    def __init__(self, wizard: QuickSetupView):
        super().__init__(timeout=300)
        self.wizard = wizard
        current = saved_names(wizard.guild.id)
        self.inputs = {}
        for key, label in self.LABELS.items():
            field = discord.ui.TextInput(label=label, default=current[key], max_length=60)
            self.inputs[key] = field
            self.add_item(field)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        names = {key: field.value.strip() or DEFAULT_NAMES[key] for key, field in self.inputs.items()}
        guild_config.update(self.wizard.guild.id, names=names)
        await self.wizard._again(interaction, "✅ Names updated. The fancy styling is added automatically.")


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


# Actions -------------------------------------------------------------------
async def quick_setup(guild: discord.Guild, reason: str = "Mew setup",
                      category_id: Optional[int] = None, wild_id: Optional[int] = None) -> str:
    """Create (or reuse) the category and channels and save them in the config.

    category_id / wild_id are channels the admin already has; Mew uses them but
    never renames or deletes them.
    """
    config = guild_config.get(guild.id)
    created = list(config.get("created_channels", []))
    channel_ids = dict(config.get("channel_ids") or {})
    names = styled_names(saved_names(guild.id))
    made: List[str] = []
    updated: List[str] = []

    def remember(channel) -> None:
        # Saved straight away so a half-finished setup can still be cleaned up.
        created.append(channel.id)
        guild_config.update(guild.id, created_channels=list(dict.fromkeys(created)))

    category = guild.get_channel(category_id or 0)
    if category is None:
        previous = guild.get_channel(config.get("category_id") or 0)
        if previous is not None and previous.id in created:
            category = previous
            if category.name != names["category"]:
                await category.edit(name=names["category"], reason=reason)
        else:
            category = discord.utils.get(guild.categories, name=names["category"])
    if category is None:
        overwrites = {}
        if guild.me is not None:
            overwrites[guild.me] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True, embed_links=True, attach_files=True,
                read_message_history=True)
        category = await guild.create_category(names["category"], overwrites=overwrites, reason=reason)
        remember(category)

    channels = {}
    new_center = None
    for key, topic in CHANNELS.items():
        if key == "wild" and wild_id and guild.get_channel(wild_id):
            channels[key] = guild.get_channel(wild_id)
            continue
        name = names[key]
        channel = guild.get_channel(channel_ids.get(key) or 0)
        if channel is not None and channel.id in created:
            changes = {}
            if channel.name != name:
                changes["name"] = name
            if channel.category_id != category.id:
                changes["category"] = category
            if changes:
                await channel.edit(reason=reason, **changes)
                updated.append(channel.mention)
        else:
            channel = discord.utils.get(category.text_channels, name=name)
        if channel is None:
            channel = await category.create_text_channel(name, topic=topic, reason=reason)
            remember(channel)
            made.append(channel.mention)
            if key == "center":
                new_center = channel
        channels[key] = channel
        channel_ids[key] = channel.id
        guild_config.update(guild.id, channel_ids=dict(channel_ids))

    guild_config.update(
        guild.id,
        category_id=category.id,
        spawn_channels=[channels["wild"].id],
        battle_channel=channels["arena"].id,
    )
    if new_center is not None:
        try:
            await new_center.send(embed=welcome_embed({k: channels[k].mention for k in ("wild", "arena")}))
        except discord.HTTPException:
            pass

    parts = []
    if made:
        parts.append("Created " + ", ".join(made) + ".")
    if updated:
        parts.append("Updated " + ", ".join(updated) + ".")
    return " ".join(parts) or "All channels already existed, so I just linked them up."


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
        channel_ids={k: v for k, v in (config.get("channel_ids") or {}).items() if v not in deleted},
        spawn_channels=[c for c in config.get("spawn_channels", []) if c not in deleted],
        battle_channel=None if battle_channel in deleted else battle_channel,
        category_id=None if config.get("category_id") in deleted else config.get("category_id"),
    )
    return len(deleted)
