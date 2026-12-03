import os
import random

import discord

import discobot_modules.action_timers as at
import discobot_modules.emoji_actions as ea
import discobot_modules.dice as dice
import discobot_modules.egg as egg
from discobot_modules.pretty_disco import pretty_listen
import discobot_modules.text_coloring as tc

import classes
import dex
import embeds
import users
import db
import encounters
import economy
import battle


print("Modules Imported.")

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

# Channel wild Pokémon spawn in. Set HOME_CHANNEL=0 to spawn wherever people chat.
home_channel = int(os.environ.get("HOME_CHANNEL", "1093393965539139644"))
admin_uids = [145031705303056384, 291107598030340106]
SPAWN_RATE = 0.02


@client.event
async def on_ready():
    msg = "Mew pokebot active."
    print(msg)
    channel = client.get_channel(home_channel) if home_channel else None
    if channel:
        await channel.send(msg)
    await at.iterate_timers()


@client.event
async def on_reaction_add(reaction, user):
    # Ignore all reactions from the bot itself
    if user == client.user:
        return
    await ea.action_listen_list(reaction, user)


async def dex_command(message, args):
    """!dex, !dex <name|#> [shiny], !dex missing [gen] [page]"""
    if not args:
        await message.reply(embed=embeds.dex_progress(message.author))
        return
    if args[0] in ("missing", "need", "unseen"):
        gen = int(args[1]) if len(args) > 1 and args[1].isdigit() else None
        page = int(args[2]) if len(args) > 2 and args[2].isdigit() else 1
        await message.reply(embed=embeds.dex_missing(message.author, gen, page))
        return
    shiny = "shiny" in args
    query = " ".join(a for a in args if a != "shiny")
    if query.isdigit():
        number = int(query)
        if not 1 <= number <= dex.MAX_DEX:
            await message.reply(f"The National Pokédex goes from #1 to #{dex.MAX_DEX}.")
            return
        species = classes.Species.load_index(number)
    else:
        data, suggestions = dex.search_species(query)
        species = classes.Species.load_index(data["id"]) if data else None
        if species is None:
            hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
            await message.reply(f"I couldn't find a Pokémon called \"{query}\".{hint}")
            return
    await message.reply(embed=embeds.pokedex(species, shiny=shiny, viewer_id=message.author.id))


async def lookup_command(message, args, kind):
    query = " ".join(args)
    if not query:
        await message.reply(f"Try `!{kind} <name>`.")
        return
    if kind == "move":
        found, suggestions = dex.search_move(query)
        render = embeds.move_info
    else:
        found, suggestions = dex.search_ability(query)
        render = embeds.ability_info
    if not found:
        hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
        await message.reply(f"I couldn't find that {kind}.{hint}")
        return
    await message.reply(embed=render(found))


async def type_command(message, args):
    if not args:
        await message.reply("Try `!type fire`, `!type water ground`, or `!type gyarados`.")
        return
    valid = {t.lower(): t for t in dex.typechart()}
    types = [valid[a] for a in args if a in valid]
    if types and len(types) == len(args):
        await message.reply(embed=embeds.type_info(types[:2], " / ".join(types[:2])))
        return
    data, suggestions = dex.search_species(" ".join(args))
    if not data:
        hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
        await message.reply(f"That isn't a type or Pokémon I know.{hint}")
        return
    await message.reply(embed=embeds.type_info(data["types"], f"{data['name']} ({' / '.join(data['types'])})"))


async def summary_command(message, args):
    index = int(args[0]) if args and args[0].isdigit() else 1
    if index <= 0:
        await message.reply("Pokémon numbers start at 1.")
        return
    roster = db.USERS[message.author.id]["pokemon"]
    if not roster:
        await message.reply("You haven't caught any Pokémon yet!")
        return
    if index > len(roster):
        await message.reply(f"You only have {len(roster)} Pokémon. See them all with `!box`.")
        return
    _, mon = users.get_collection_mon(message.author.id, index)
    if mon is None:
        await message.reply("I couldn't find that Pokémon in your collection.")
        return
    await message.reply(embed=embeds.pokemon_summary(mon))


async def buy_command(message, args):
    if not args:
        await message.reply("What would you like to buy? Try `!buy pokeball` or `!buy ultra ball 5`. See `!shop`.")
        return
    qty = 1
    tokens = list(args)
    if len(tokens) > 1 and tokens[-1].isdigit():
        qty = int(tokens.pop())
    key, suggestions = economy.resolve_item(" ".join(tokens))
    if not key:
        hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
        await message.reply(f"That item isn't in stock right now.{hint}")
        return
    await economy.buy(message, key, qty)


async def battle_command(message, args):
    author_id = message.author.id
    if not message.mentions:
        await message.reply("Mention a trainer to battle, e.g. `!battle @Mew`. Add `50` or `100` to level everyone to that level.")
        return
    opponent = message.mentions[0]
    if opponent.id == author_id:
        await message.reply("You can't battle yourself!")
        return
    if opponent.bot:
        await message.reply("Battling bots isn't supported yet.")
        return
    level = None
    for a in args:
        if a.isdigit() and int(a) in range(1, 101):
            level = int(a)
    if opponent.id not in db.USERS:
        users.new_user(opponent)
    users.ensure_user_record(opponent.id)
    users.update_display_name(opponent)
    if battle.user_in_battle(author_id):
        await message.reply("You're already in a battle! Finish it or use `!forfeit`.")
        return
    if battle.user_in_battle(opponent.id):
        await message.reply(f"{opponent.display_name} is already in a battle.")
        return
    challenger_party = users.get_party_members(author_id)
    if not challenger_party:
        await message.reply("Set up a party with `!party add <number>` before battling!")
        return
    opponent_party = users.get_party_members(opponent.id)
    if not opponent_party:
        await message.reply(f"{opponent.mention} doesn't have a party ready yet.")
        return
    await battle.start_trainer_battle(
        message,
        author_id,
        getattr(message.author, "display_name", message.author.name),
        challenger_party,
        opponent.id,
        getattr(opponent, "display_name", opponent.name),
        opponent_party,
        level=level,
    )


async def admin_command(message, command, args):
    if command == "!save":
        db.save_db()
        await message.channel.send("Saved database.")
    elif command in ["]", "die", "kill"]:
        await message.channel.send("Saving database and killing bot process...")
        db.save_db()
        await client.close()
    elif command == "!makpkmn" and args:
        species = classes.Species.load_index(args[0])
        if species is None:
            await message.reply("Unknown Pokémon.")
            return
        nickname = args[1] if len(args) > 1 and not args[1].isdigit() else None
        level = next((int(a) for a in args[1:] if a.isdigit()), 5)
        shiny = True if "shiny" in args else None
        newmon = classes.Individual(species, nickname=nickname, level=level, shiny=shiny)
        users.catch_pokemon(message.author.id, newmon, "pokeball")
        await message.reply(f"Created {newmon.display()}.")
    elif command == "!spawn":
        mon = None
        if args:
            species = classes.Species.load_index(" ".join(a for a in args if a != "shiny"))
            if species:
                mon = classes.Individual(species, level=classes._wild_level(species), shiny=True if "shiny" in args else None)
        await encounters.new_encounter(message.channel, mon)
    elif command == "!givebp" and message.mentions and args and args[-1].lstrip("-").isdigit():
        target = message.mentions[0]
        if target.id not in db.USERS:
            users.new_user(target)
        total = users.adjust_bp(target.id, int(args[-1]))
        await message.reply(f"{target.display_name} now has {total} BP.")
    elif command == "!giveitem" and message.mentions and len(args) >= 2:
        target = message.mentions[0]
        tokens = [a for a in args if not a.startswith("<@")]
        qty = int(tokens.pop()) if len(tokens) > 1 and tokens[-1].isdigit() else 1
        key, _ = economy.resolve_item(" ".join(tokens))
        if not key:
            await message.reply("Unknown item.")
            return
        if target.id not in db.USERS:
            users.new_user(target)
        economy.user_gain_item(target.id, key, qty)
        await message.reply(f"Gave {qty}× {db.ITEMS[key]['name']} to {target.display_name}.")


@client.event
async def on_message(message):
    if message.author == client.user or message.author.bot:
        return

    msg = message.content
    msgl = msg.lower()
    parts = msgl.split() or ["."]  # Handle image-only / whitespace messages
    command = parts[0]
    args = parts[1:]

    author_id = message.author.id
    award_chat_bp = True
    if author_id not in db.USERS:
        users.new_user(message.author)
    users.ensure_user_record(author_id)
    users.update_display_name(message.author)

    if command == "!hello":
        await message.channel.send("hi :)")
    elif command == "!help":
        await message.reply(embed=embeds.help())
    elif command in ["!dev", "!github", "!source", "!comms", "!plug", "!shamelessplug", "!butte", "!gay"]:
        await message.reply(embed=embeds.plug())
    elif client.user and command in (client.user.mention, f"<@!{client.user.id}>", "!profile"):
        await users.profile(message)
    elif command == "!roll":
        await dice.roll(message)
    elif command == "!egg":
        await egg.egg_timer(message)
    elif command in ("!shop", "!mart"):
        await economy.send_shop_screen(message, args)
    elif command == "!buy":
        await buy_command(message, args)
    elif command in ("!bag", "!items", "!inventory"):
        await economy.bag(message)
    elif command in ("!dex", "!pokedex"):
        await dex_command(message, args)
    elif command == "!move":
        await lookup_command(message, args, "move")
    elif command == "!ability":
        await lookup_command(message, args, "ability")
    elif command in ("!type", "!weak", "!weakness"):
        await type_command(message, args)
    elif command == "!summary":
        await summary_command(message, args)
    elif command == "!party":
        await users.party_command(message, args)
    elif command in ("!box", "!pc"):
        await users.box_command(message, args)
    elif command == "!train":
        await users.train_command(message, args)
    elif command == "!moves":
        await users.moves_command(message, args)
    elif command in ("!learn", "!teach"):
        await users.learn_command(message, args)
    elif command == "!evolve":
        await users.evolve_command(message, args)
    elif command in ("!nick", "!nickname"):
        await users.nickname_command(message, args)
    elif command == "!release":
        await users.release_command(message, args)
    elif command == "!leaderboard":
        board_key = args[0] if args else "bp"
        boards = {
            "bp": embeds.leaderboard_bp,
            "mons": embeds.leaderboard_most_mons,
            "pokemon": embeds.leaderboard_most_mons,
            "dex": embeds.leaderboard_dex,
            "wins": embeds.leaderboard_wins,
            "wlr": embeds.leaderboard_wlr,
        }
        board_func = boards.get(board_key)
        if board_func:
            await message.reply(embed=board_func())
        else:
            await message.reply("Unknown leaderboard. Try `bp`, `mons`, `dex`, `wins`, or `wlr`.")
    elif command == "!battle":
        award_chat_bp = False
        await battle_command(message, args)
    elif command == "!forfeit":
        if not await battle.forfeit(author_id):
            await message.reply("You're not in a battle.")

    # Award bp to chatters.
    if award_chat_bp:
        users.adjust_bp(author_id, 1)

    # Random Spawns
    channel = client.get_channel(home_channel) if home_channel else None
    await encounters.roll_possible_encounter(channel or message.channel, SPAWN_RATE)

    if author_id in admin_uids:
        if msgl == "!admin help":
            await message.reply(embed=embeds.admin_help())
        await admin_command(message, command, args)

    # memes
    if msgl == "mew come here":
        await message.channel.send("https://www.youtube.com/watch?v=krKfi0voUGA")

    pretty_listen(message)
    await at.listen_timers(message)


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
    client.run(token)


if __name__ == "__main__":
    login()
