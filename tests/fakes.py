"""
Stand-in Discord objects so commands, buttons and dropdowns can be tested
without connecting to Discord. Every embed and view the bot sends is checked
against Discord's size limits.
"""
from __future__ import annotations

import itertools
import traceback
from typing import Dict, List, Optional

import discord
from discord import app_commands

_ids = itertools.count(5000)
MESSAGES: Dict[int, "FakeMessage"] = {}


class CommandError(AssertionError):
    pass


def check_embed(em: Optional[discord.Embed]) -> None:
    if em is None or em is discord.utils.MISSING:
        return
    d = em.to_dict()
    total = len(d.get("title", "")) + len(d.get("description", ""))
    assert len(d.get("title", "")) <= 256, "embed title too long"
    assert len(d.get("description", "")) <= 4096, "embed description too long"
    assert len(d.get("fields", [])) <= 25, "too many embed fields"
    for f in d.get("fields", []):
        assert 0 < len(f["name"]) <= 256, ("bad field name", f["name"])
        assert 0 < len(f["value"]) <= 1024, ("bad field value", f["name"], len(f["value"]))
        total += len(f["name"]) + len(f["value"])
    total += len(d.get("footer", {}).get("text", ""))
    assert total <= 6000, f"embed too long ({total})"


def check_view(v) -> None:
    if v is None or v is discord.utils.MISSING:
        return
    assert len(v.children) <= 25
    rows: Dict[int, int] = {}
    for item in v.children:
        if isinstance(item, discord.ui.Button):
            assert len(item.label or "") <= 80
        if isinstance(item, discord.ui.Select) and not isinstance(
                item, (discord.ui.ChannelSelect, discord.ui.RoleSelect, discord.ui.UserSelect)):
            assert 1 <= len(item.options) <= 25
            for o in item.options:
                assert len(o.label) <= 100 and len(o.description or "") <= 100
        if item.row is not None:
            width = 5 if isinstance(item, discord.ui.Select) else 1
            rows[item.row] = rows.get(item.row, 0) + width
            assert rows[item.row] <= 5, f"row {item.row} overfull"


class FakeMessage:
    def __init__(self, channel, content=None, embed=None, view=None, files=()):
        self.files = list(files)
        self.id = next(_ids)
        self.channel = channel
        self.content = content
        self.embed = embed
        self.view = view
        self.ephemeral = False
        self.jump_url = f"https://discord.com/channels/x/{getattr(channel, 'id', 0)}/{self.id}"
        MESSAGES[self.id] = self

    async def edit(self, content=discord.utils.MISSING, embed=discord.utils.MISSING, view=discord.utils.MISSING, **kw):
        if content is not discord.utils.MISSING:
            self.content = content
        if embed is not discord.utils.MISSING:
            check_embed(embed)
            self.embed = embed
        if view is not discord.utils.MISSING:
            check_view(view)
            self.view = view
        if "attachments" in kw:
            self.files = list(kw["attachments"])
        return self

    async def delete(self):
        pass


async def _send(self, content=None, embed=None, view=None, **kw):
    check_embed(embed)
    check_view(view)
    files = [kw["file"]] if kw.get("file") else list(kw.get("files") or [])
    m = FakeMessage(self, content, embed, view, files)
    self.messages.append(m)
    return m


class _MissingMessage:
    def __init__(self, message_id):
        self.id = message_id

    async def edit(self, **kw):
        response = type("R", (), {"status": 404, "reason": "Not Found"})()
        raise discord.NotFound(response, "Unknown Message")


class FakeText(discord.TextChannel):
    def __init__(self, guild, name, topic=None, category=None):
        self.id = next(_ids)
        self.name = name
        self.guild = guild
        self.topic = topic
        self.category_id = category.id if category else None
        self.messages: List[FakeMessage] = []
        self.nsfw = False
        self.position = 0

    send = _send

    def get_partial_message(self, message_id):
        message = MESSAGES.get(message_id)
        if message is None or message.channel is not self:
            return _MissingMessage(message_id)
        return message

    @property
    def type(self):
        return discord.ChannelType.text

    @property
    def mention(self):
        return f"<#{self.id}>"

    async def delete(self, reason=None):
        self.guild._channels.pop(self.id, None)

    async def edit(self, reason=None, name=None, category=None):
        if name is not None:
            self.name = name
        if category is not None:
            self.category_id = category.id

    def permissions_for(self, member):
        return discord.Permissions.all()


class FakeCategory(discord.CategoryChannel):
    def __init__(self, guild, name):
        self.id = next(_ids)
        self.name = name
        self.guild = guild
        self.position = 0

    @property
    def channels(self):
        return [c for c in self.guild._channels.values() if getattr(c, "category_id", None) == self.id]

    @property
    def text_channels(self):
        return self.channels

    @property
    def mention(self):
        return f"<#{self.id}>"

    async def edit(self, reason=None, name=None):
        if name is not None:
            self.name = name

    async def create_text_channel(self, name, topic=None, reason=None, overwrites=None):
        c = FakeText(self.guild, name, topic, self)
        c.given_overwrites = overwrites or {}
        self.guild._channels[c.id] = c
        return c

    async def delete(self, reason=None):
        self.guild._channels.pop(self.id, None)


class FakeRole:
    def __init__(self, rid, name, mentionable=True):
        self.id = rid
        self.name = name
        self.mentionable = mentionable
        self.mention = f"<@&{rid}>"

    def is_default(self):
        return self.name == "@everyone"


class FakeMember:
    bot = False

    def __init__(self, uid, name, admin=False):
        self.id = uid
        self.name = name
        self.display_name = name
        self.mention = f"<@{uid}>"
        self.display_avatar = None
        self.guild_permissions = discord.Permissions.all() if admin else discord.Permissions.none()

    def __eq__(self, other):
        return getattr(other, "id", None) == self.id

    def __hash__(self):
        return self.id

    def __str__(self):
        return self.name


class FakeGuild:
    def __init__(self, gid=777, name="Test Server"):
        self.id = gid
        self.name = name
        self._channels = {}
        self._roles = {}
        self.me = FakeMember(999, "Mew", admin=True)
        self.default_role = FakeRole(gid, "@everyone")
        self.general = FakeText(self, "general")
        self._channels[self.general.id] = self.general
        self.system_channel = self.general

    def get_channel(self, cid):
        return self._channels.get(cid)

    def get_role(self, rid):
        return self._roles.get(rid)

    def add_role(self, name, mentionable=True) -> FakeRole:
        role = FakeRole(next(_ids), name, mentionable)
        self._roles[role.id] = role
        return role

    @property
    def categories(self):
        return [c for c in self._channels.values() if isinstance(c, FakeCategory)]

    @property
    def text_channels(self):
        return [c for c in self._channels.values() if isinstance(c, FakeText)]

    async def create_category(self, name, overwrites=None, reason=None):
        c = FakeCategory(self, name)
        self._channels[c.id] = c
        return c


class FakeResponse:
    def __init__(self, inter):
        self.inter = inter
        self._done = False
        self.modal = None

    def is_done(self):
        return self._done

    async def send_message(self, content=None, embed=None, view=None, ephemeral=False, **kw):
        assert not self._done, "responded twice"
        self._done = True
        check_embed(embed)
        check_view(view)
        m = FakeMessage(self.inter.channel, content, embed, view)
        m.ephemeral = ephemeral
        self.inter._original = m
        self.inter.sent.append(m)

    async def edit_message(self, content=discord.utils.MISSING, embed=discord.utils.MISSING,
                           view=discord.utils.MISSING, **kw):
        assert not self._done, "responded twice"
        self._done = True
        await self.inter.message.edit(content=content, embed=embed, view=view)

    async def defer(self, **kw):
        assert not self._done, "responded twice"
        self._done = True

    async def send_modal(self, modal):
        assert not self._done, "responded twice"
        self._done = True
        self.modal = modal


class FakeFollowup:
    def __init__(self, inter):
        self.inter = inter

    async def send(self, content=None, embed=None, view=None, ephemeral=False, **kw):
        check_embed(embed)
        check_view(view)
        m = FakeMessage(self.inter.channel, content, embed, view)
        m.ephemeral = ephemeral
        self.inter.sent.append(m)
        return m


class FakeInteraction:
    def __init__(self, client, user, guild, channel, message=None, **namespace):
        self.client = client
        self.user = user
        self.guild = guild
        self.channel = channel
        self.message = message
        self.guild_id = guild.id if guild else None
        self.channel_id = channel.id
        self.response = FakeResponse(self)
        self.followup = FakeFollowup(self)
        self.sent: List[FakeMessage] = []
        self.namespace = app_commands.Namespace.__new__(app_commands.Namespace)
        self.namespace.__dict__.update(namespace)
        self.command = None
        self._original = None
        self.app_permissions = discord.Permissions.all()

    async def original_response(self):
        return self._original

    async def edit_original_response(self, **kw):
        await (self.message or self._original).edit(**kw)

    def text(self) -> str:
        parts = []
        for m in self.sent:
            parts.append(m.content or "")
            if m.embed:
                parts.append(_embed_text(m.embed))
        if self.message is not None:
            parts.append(self.message.content or "")
            if self.message.embed:
                parts.append(_embed_text(self.message.embed))
        return "\n".join(p for p in parts if p)


def _embed_text(em: discord.Embed) -> str:
    d = em.to_dict()
    bits = [d.get("title", ""), d.get("description", "")]
    for f in d.get("fields", []):
        bits += [f["name"], f["value"]]
    bits.append(d.get("footer", {}).get("text", ""))
    return "\n".join(b for b in bits if b)


class FakePartialChannel:
    """What client.get_partial_messageable() returns after a restart."""

    def __init__(self, channel_id, real=None):
        self.id = channel_id
        self.real = real
        self.messages: List[FakeMessage] = []

    async def send(self, content=None, embed=None, view=None, **kw):
        if self.real is not None:
            return await self.real.send(content, embed=embed, view=view, **kw)
        return await _send(self, content, embed=embed, view=view)

    def get_partial_message(self, message_id):
        return MESSAGES[message_id]

    @property
    def mention(self):
        return f"<#{self.id}>"


class FakeClient:
    """Enough of discord.Client for persist.restore_all()."""

    def __init__(self, guilds=()):
        self.views: Dict[int, discord.ui.View] = {}
        self.guilds = list(guilds)

    def get_partial_messageable(self, channel_id):
        for guild in self.guilds:
            real = guild.get_channel(channel_id)
            if real is not None:
                return FakePartialChannel(channel_id, real)
        return FakePartialChannel(channel_id)

    def add_view(self, view, message_id=None):
        assert view.is_persistent(), f"{type(view).__name__} is not persistent"
        self.views[message_id] = view
        if message_id in MESSAGES:
            MESSAGES[message_id].view = view


class Harness:
    """Run commands and click buttons like a Discord user would."""

    def __init__(self, tree, client=None, guild=None):
        self.tree = tree
        self.client = client
        self.guild = guild or FakeGuild()

    def command(self, path):
        parts = path.split()
        c = self.tree.get_command(parts[0])
        assert c is not None, f"no command /{parts[0]}"
        for p in parts[1:]:
            c = c.get_command(p)
        return c

    async def run(self, user, path, channel=None, **kwargs) -> FakeInteraction:
        inter = FakeInteraction(self.client, user, self.guild, channel or self.guild.general)
        try:
            await self.tree.interaction_check(inter)
            await self.command(path).callback(inter, **kwargs)
        except Exception as error:
            raise CommandError(f"/{path} crashed:\n{traceback.format_exc()}") from error
        return inter

    async def click(self, item, user, message, **namespace) -> FakeInteraction:
        inter = FakeInteraction(self.client, user, self.guild, message.channel, message=message, **namespace)
        view = item.view
        try:
            if view is not None and not await view.interaction_check(inter):
                return inter
            await item.callback(inter)
        except Exception as error:
            raise CommandError(f"clicking {getattr(item, 'label', item)!r} crashed:\n{traceback.format_exc()}") from error
        return inter

    async def select(self, select, values, user, message) -> FakeInteraction:
        select._values = list(values)
        return await self.click(select, user, message)

    async def submit_modal(self, modal, user, message, **fields) -> FakeInteraction:
        for item in modal.children:
            for name, value in fields.items():
                if getattr(modal, name, None) is item:
                    item._value = value
        inter = FakeInteraction(self.client, user, self.guild, message.channel, message=message)
        if not await modal.interaction_check(inter):
            return inter
        await modal.on_submit(inter)
        return inter


def button(view, label) -> discord.ui.Button:
    for item in view.children:
        if isinstance(item, discord.ui.Button) and item.label and item.label.startswith(label):
            return item
    raise KeyError(f"no button {label!r} in {[getattr(i, 'label', None) for i in view.children]}")


def selects(view, kind=discord.ui.Select):
    return [i for i in view.children if isinstance(i, kind)]
