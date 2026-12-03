import random

from discobot_modules.emoji_actions import Emoji_Action as ea
from discobot_modules.emoji_actions import action_button_list
from discobot_modules.emoji_actions import ea_response as er

from db import USERS
from db import ITEMS

import battle
import battle_engine
import classes
import embeds
import economy
import users

"""
This module handles the behavior of the wild encounter system.
"""

BALL_REACTIONS = (
    ("<:poke:1092956340349046844>", "pokeball"),
    ("<:great:1092956339166248961>", "greatball"),
    ("<:ultra:1092956341670252624>", "ultraball"),
)


async def roll_possible_encounter(channel, probability):
    if random.random() <= probability:
        await new_encounter(channel)


async def new_encounter(channel, mon: classes.Individual = None):
    mon = mon or classes.random_encounter()
    em = embeds.wild_encounter(mon)
    encounter_message = await channel.send(embed=em)
    state = {"done": False}

    async def _check_user(reactor):
        if reactor.id not in USERS:
            await encounter_message.channel.send(f"{reactor.mention}, you need to ping the bot to set up first!")
            return False
        users.ensure_user_record(reactor.id)
        users.update_display_name(reactor)
        users.mark_seen(reactor.id, [mon.species])
        return True

    async def fight(args):
        reactor = args[1]
        if state["done"] or not await _check_user(reactor):
            return er(complete_action=False)
        if battle.user_in_battle(reactor.id):
            await encounter_message.channel.send(f"{reactor.mention}, finish your current battle first (or `!forfeit`).")
            return er(complete_action=False)
        party_members = users.get_party_members(reactor.id)
        if not party_members:
            await encounter_message.channel.send(f"{reactor.mention}, set up a party first with `!party add <number>`!")
            return er(complete_action=False)
        state["done"] = True
        await battle.start_wild_battle(
            encounter_message.channel,
            reactor.id,
            getattr(reactor, "display_name", reactor.name),
            party_members,
            mon,
        )
        await encounter_message.delete()
        return er(remove_dis_post=True, remove_reaction=False)

    async def catch(args, ball="pokeball"):
        reactor = args[1]
        if state["done"] or not await _check_user(reactor):
            return er(complete_action=False)
        ballname = ITEMS[ball]["name"]
        if not economy.user_spend_item(reactor.id, ball):
            await encounter_message.channel.send(f"{reactor.mention}, you don't have any {ballname}s! Buy some with `!buy {ball}`.")
            return er(complete_action=False)
        max_hp = mon.max_hp()
        shakes, caught = battle_engine.catch_attempt(mon.species.catch_rate, max_hp, max_hp, None, float(ITEMS[ball]["catch_rate"]))
        if caught:
            state["done"] = True
            users.catch_pokemon(reactor.id, mon, ball)
            shiny = " ✨" if mon.shiny else ""
            await encounter_message.channel.send(
                f"{'...' * 3} Gotcha! Congratulations, {reactor.mention}, you caught **{mon.species.name}**{shiny} "
                f"(Lv{mon.level}, {mon.nature})! It was registered in your Pokédex."
            )
            return er(remove_dis_post=True, clear_reactions=True)
        lines = ["Oh no! It broke free!", "Aww! It appeared to be caught!", "Aargh! Almost had it!", "Gah! It was so close, too!"]
        await encounter_message.channel.send(
            f"{reactor.mention} threw a {ballname}! {'...' * shakes} {lines[min(3, shakes)]} "
            "*(Tip: battle it with ⚔ to lower its HP or inflict a status first.)*"
        )
        return er(complete_action=False)

    actions = [ea("⚔", "Fight", fight, pass_user=True)]
    for emoji, key in BALL_REACTIONS:
        actions.append(ea(emoji, key, (lambda k: (lambda a: catch(a, k)))(key), pass_user=True))
    await action_button_list(encounter_message, actions)
