"""
Mew Pokébot entry point.

All interaction happens through slash commands (slash_commands.py) and
buttons. Plain chat messages are only used to award BP and (on servers that
use chat spawns instead of timed spawns) roll for wild Pokémon, so the
privileged Message Content intent isn't needed.

Battles, wild Pokémon, challenges and trades are saved as they change, so
their buttons keep working after a restart (persist.py).

Environment variables:
  DISCORD_TOKEN   bot token (or put it in a file called `token`)
  DEV_GUILD       optional server id: commands appear there instantly (global sync can take up to an hour)
  BOT_OWNERS      optional extra owner user ids, comma separated
  MEWBOT_DB       optional path of the database file (default: data/mewbot.db)
"""
import asyncio
import os
import random
import traceback

import discord
from discord import app_commands

import discobot_modules.action_timers as at
import discobot_modules.text_coloring as tc

import channel_guides
import db
import encounters
import guild_config
import board
import persist
import quests
import slash_commands  # also loads battle, gyms, ranked and trade, which register their restorers
import users

print("Modules Imported.")


class MewBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()  # no privileged intents needed
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        slash_commands.register(self.tree)
        self.timer_task = None
        self.sweep_task = None
        self.board_task = None
        self.spawn_task = None
        self.guide_task = None

    async def setup_hook(self) -> None:
        db.connection()
        restored = await persist.restore_all(self)
        if restored:
            print(f"Restored {restored} battle(s), wild Pokémon, challenge(s) and trade(s) from before the restart.")
        self.timer_task = asyncio.create_task(at.iterate_timers())
        self.sweep_task = asyncio.create_task(self._sweep_after_ready())
        self.board_task = asyncio.create_task(board.update_loop(self))
        self.spawn_task = asyncio.create_task(encounters.timed_loop(self))
        self.guide_task = asyncio.create_task(channel_guides.refresh_loop(self))
        dev_guild = os.environ.get("DEV_GUILD")
        if dev_guild and dev_guild.isdigit():
            guild = discord.Object(id=int(dev_guild))
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            print(f"Synced {len(synced)} commands to dev server {dev_guild}.")
        synced = await self.tree.sync()
        print(f"Synced {len(synced)} global commands (new commands can take up to an hour to show everywhere).")

    async def _sweep_after_ready(self) -> None:
        # Anything that expired while the bot was offline (a wild Pokémon that should have fled...)
        # is handled once we're connected, then every few seconds.
        await self.wait_until_ready()
        await persist.sweep()
        await persist.sweep_loop()


client = MewBot()


@client.event
async def on_ready():
    print(f"Mew pokebot active as {client.user} in {len(client.guilds)} server(s).")


@client.event
async def on_guild_join(guild: discord.Guild):
    """Point whoever added the bot at /setup."""
    channel = guild.system_channel
    if channel is None or not channel.permissions_for(guild.me).send_messages:
        channel = next((c for c in guild.text_channels if c.permissions_for(guild.me).send_messages), None)
    if channel:
        embed = discord.Embed(
            title="Thanks for adding Mew! 🐾",
            description=(
                "An admin can run **/setup** to create Pokémon channels and choose where wild Pokémon spawn.\n"
                "Everyone else: try **/help**, **/profile** and **/dex**!"
            ),
            color=0xE12005,
        )
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            pass


@client.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.MissingPermissions):
        text = "You don't have permission to use this command."
    elif isinstance(error, app_commands.NoPrivateMessage):
        text = "This command only works in a server."
    elif isinstance(error, app_commands.TransformerError):
        text = "I couldn't understand one of those options. Try picking from the suggestions."
    else:
        text = "Something went wrong running that command. 😵"
        name = interaction.command.name if interaction.command else "?"
        print(f"{tc.R}Error in /{name}:{tc.W}")
        traceback.print_exception(type(error), error, error.__traceback__)
    try:
        if interaction.response.is_done():
            await interaction.followup.send(text, ephemeral=True)
        else:
            await interaction.response.send_message(text, ephemeral=True)
    except discord.HTTPException:
        pass


@client.event
async def on_message(message: discord.Message):
    """Chatting earns BP, counts towards quests and can make wild Pokémon appear."""
    if message.author.bot or message.guild is None:
        return
    db.use_guild(message.guild.id)
    users.register(message.author)
    config = guild_config.get(message.guild.id)
    bp = int(config.get("bp_per_message", 1))
    if bp:
        users.adjust_bp(message.author.id, bp)
    quests.record(message.author.id, "chat")
    encounters.note_chat(message.guild.id, message.channel.id)

    # Chat spawns. Servers on timed spawns have a probability of 0 here: encounters.timed_loop spawns for them.
    if random.random() < guild_config.spawn_probability(message.guild.id) and \
            encounters.cooldown_ready(message.guild.id):
        channel = encounters.pick_spawn_channel(message.guild, message.channel)
        encounters.mark_spawned(message.guild.id)
        try:
            await encounters.new_encounter(channel)
        except discord.HTTPException as error:
            print(f"{tc.O}Couldn't spawn in #{getattr(channel, 'name', '?')}: {error}{tc.W}")


def login():
    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        try:
            with open("token", "r") as keyfile:
                token = keyfile.read().strip()
        except OSError:
            print(f"\n\n{tc.R}WARNING: RUNNING BOT FAILED.\n\n{tc.O}Put your bot token in a file called `token` "
                  f"or the DISCORD_TOKEN environment variable. If you don't have one, create a bot in the Discord developer portal. {tc.W}\n\n")
            raise
    try:
        client.run(token)
    finally:
        db.save_db()


if __name__ == "__main__":
    login()
