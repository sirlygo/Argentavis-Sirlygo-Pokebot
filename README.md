
# Mew Pokébot

A Discord bot where wild Pokémon spawn as people chat. Catch them, fill your Pokédex, train your team and battle other trainers.
Chatting earns battle points (BP) to spend in the shop.

## Running it

```
pip install -r requirements.txt
echo "YOUR_BOT_TOKEN" > token        # or set DISCORD_TOKEN
HOME_CHANNEL=123456789 python3 main.py   # channel id where Pokémon spawn (0 = wherever people chat)
```

The bot needs the **Message Content** intent and the Add Reactions / Manage Messages permissions.

## Features

* **All 1,025 Pokémon (Gen 1–9)** plus regional forms (Alolan, Galarian, Hisuian, Paldean). Megas and other battle forms are in the Pokédex.
* **A real Pokédex**: `!dex <name or #>` shows the Pokédex entry text, category, typing, base stats, abilities (with descriptions),
  height/weight, gender ratio, catch rate, growth rate, EV yield, egg groups, the full evolution tree with methods,
  type weaknesses and resistances, Smogon/Showdown tier and other forms. Add `shiny` to see the shiny sprite.
  `!dex` shows your seen/caught progress per generation, `!dex missing [gen]` lists what you still need.
  Also `!move`, `!ability` and `!type`.
* **Individual Pokémon** have IVs, EVs, natures, abilities (1/50 chance of the hidden ability), gender, friendship,
  real growth-rate experience curves and real stats. Shinies are 1/4096 and use shiny sprites.
* **Showdown-accurate battles**: real base stats, ~830 moves with their real power, accuracy, PP, priority and effects,
  learnsets, the type chart, STAB, critical hits, stat stages, burn/paralysis/poison/toxic/sleep/freeze, confusion,
  flinching, protect, recoil/drain, multi-hit moves, weather and many common abilities (Intimidate, Levitate, Sturdy,
  Huge Power, Adaptability, Technician, Multiscale, absorb abilities…). Choose moves with reactions.
  `!battle @someone 50` levels every Pokémon to 50 for a fair fight.
* **Wild battles**: weaken a wild Pokémon and throw balls from your bag, using the Gen 3/4 catch formula (HP and status matter).
* **Progression**: Pokémon gain experience and EVs from battles, learn moves as they level up, and evolve:
  automatically for level evolutions, or with `!evolve` for stones, trade items, friendship and special methods.
  `!learn` teaches level-up moves for free and TM/tutor/egg moves for BP.

Run `!help` in Discord for the full command list.

## Game data

`data/species.json`, `moves.json`, `learnsets.json`, `abilities.json`, `natures.json` and `typechart.json` are generated
from [Pokémon Showdown](https://github.com/smogon/pokemon-showdown) (via the `@pkmn/dex` package) and
[PokéAPI](https://github.com/PokeAPI/pokeapi) CSVs. To regenerate them:

```
npm install @pkmn/dex
node tools/export_showdown.js > /tmp/showdown.json
python3 tools/build_data.py /tmp/showdown.json
```


## Changelog

#### 1.0.0

* All 1,025 Pokémon plus regional forms, replacing the 36-Pokémon CSV
* Real Pokédex (`!dex`) with entry text, evolution trees, type matchups, Showdown tiers and seen/caught tracking
* New battle engine using Pokémon Showdown data: real moves, learnsets, type chart, crits, stat stages, statuses, weather, abilities
* Natures, abilities, gender, friendship, 1/4096 shinies with shiny sprites, IV judge in `!summary`
* Catch Pokémon during wild battles; real catch formula
* `!evolve`, `!learn`, `!moves`, `!box`, `!nick`, `!release`, `!bag`, `!forfeit`, `!move`, `!ability`, `!type`
* Shop sells evolution stones/items, Hyper Potion and Full Heal; `!buy <item> [qty]`
* Fixed: free switch after a faint, choices hidden from opponent, crashes on empty messages and DMs, shiny sprites never shown,
  admin help never shown, old saves migrate automatically


#### 0.1.0


* Original release.

#### 0.1.1


* Hardcoded a home channel

* Doubled pokemon spawn rate

* Catching a pokemon autosaves your profile

* You can see your pokeballs count on your profile

* updated admin help

