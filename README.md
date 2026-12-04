
# Mew Pokébot

A Discord bot where wild Pokémon spawn as people chat. Catch them, fill your Pokédex, train your team and battle other trainers.
Chatting earns battle points (BP) to spend in the shop.

## Running it

```
pip install -r requirements.txt
echo "YOUR_BOT_TOKEN" > token        # or set DISCORD_TOKEN
DEV_GUILD=123456789 python3 main.py  # DEV_GUILD is optional: commands appear in that server instantly
```

Invite the bot with the **`bot`** and **`applications.commands`** scopes and these permissions: View Channels, Send Messages,
Embed Links, Attach Files, Read Message History, and **Manage Channels** (only needed for `/setup` → Quick Setup).
Once the bot is running, **`/invite`** gives a ready-made link with exactly these permissions.
No privileged intents are needed. Global slash commands can take up to an hour to appear the first time; set `DEV_GUILD`
to your test server for instant updates.

### Server setup

A server admin (Manage Server permission) runs **`/setup`** to open the dashboard:

* **✨ Quick Setup** shows a preview first, then creates a `✦▬▬ ☆ 𝐏𝐎𝐊𝐄𝐌𝐎𝐍 ☆▬▬✦` category with `🌿〢ᴡɪʟᴅ-ᴘᴏᴋᴇᴍᴏɴ`
  (spawns), `⚔️〢ʙᴀᴛᴛʟᴇ-ᴀʀᴇɴᴀ` (trainer battles), `🏥〢ᴘᴏᴋᴇᴍᴏɴ-ᴄᴇɴᴛᴇʀ` (with a getting-started guide),
  `🏟️〢ᴘᴏᴋᴇᴍᴏɴ-ɢʏᴍ` (gym and Elite Four battles), `🏆〢ʟᴇᴀᴅᴇʀʙᴏᴀʀᴅ` (a live leaderboard only Mew posts in)
  and `💰〢ᴀᴜᴄᴛɪᴏɴ-ʜᴏᴜꜱᴇ`. Running it again on a server that already has the first three adds the new ones.
  In the preview you can pick an existing category, reuse an existing channel for wild spawns, or edit the names.
* Dropdowns pick existing **spawn channels** (up to 5) and the **battle channel**.
* **🧪 Test Spawn** makes a wild Pokémon appear right away.
* Every channel Mew uses gets an intro message explaining what it's for: how catching works in the spawn channel,
  battle commands in the arena, the Gym Leaders in the gym, the auction rules in the auction house and a
  getting-started guide in the Pokémon Center. Quick Setup posts them (also in channels that already existed);
  **📘 Post Guides** posts any that are missing and refreshes the rest, e.g. after you pick new channels.
* A checklist shows what is configured and which channels Mew can't post in.
* **🗑️ Remove** deletes only the channels Quick Setup created (with a confirmation).

The dashboard has four pages:

| Page | Settings |
|---|---|
| Channels | spawn channels, battle channel, Quick Setup, Test Spawn, Post Guides, Remove |
| Spawns | spawn rate, cooldown between spawns, a role to ping for pseudo-legendary/legendary/mythical spawns, server time zone for day/night |
| Biomes | give each spawn channel a biome (grassland, forest, water, mountain, cave, city, volcano, tundra, mystic) |
| Rewards | BP earned per message (0–100), and whether this server shares profiles with other servers or keeps its own |
| Hubs | gym channel, leaderboard channel (Mew keeps one message there up to date every 10 minutes), auction house channel |

Without setup, Pokémon spawn in whatever channel people chat in.

### Data and restarts

Everything is stored in one SQLite file, `data/mewbot.db` (change it with the `MEWBOT_DB` environment variable).
Old `data/users/*.json` and `data/guilds/*.json` files are imported automatically the first time the bot starts.
Battles, wild Pokémon, challenges and trades are saved too, so their buttons keep working after a restart.

### Tests

```
pip install -r requirements-dev.txt
python -m pytest -q
```

The tests drive the slash commands, buttons and modals with stand-in Discord objects (no token or server needed)
and run on GitHub Actions for every push.

## Features

* **PC box**: `/box` lists every Pokémon you own with page, sort and search (name, type or shiny). Pick one, then a
  party slot to swap it in, or use Add to party / Remove / Make leader / Summary. `/party view` has a Manage Party button.
* **Slash commands everywhere** with autocomplete for Pokémon, moves, abilities, items and your own collection.
  Type `/` in Discord or use `/help`.
* **Buttons instead of reactions**: wild Pokémon have Battle / Poké Ball / Great Ball / Ultra Ball buttons and run away
  after 10 minutes. Battles have Fight / Pokémon / Bag / Run / Forfeit buttons, and your move menu is **private**,
  so your opponent can't see what you picked. `/battle` sends a challenge the other trainer has to **Accept**.
* **All 1,025 Pokémon (Gen 1–9)** plus regional forms (Alolan, Galarian, Hisuian, Paldean). Megas and other battle forms are in the Pokédex.
* **Pokédex device**: `/dex` draws a red Pokédex with a sprite screen and Info / Stats / Evolution / Types screens,
  plus buttons for the previous and next number, shiny colours, other forms and the full text entry.
* **A real Pokédex**: **📄 All details** shows the Pokédex entry text, category, typing, base stats, abilities (with descriptions),
  height/weight, gender ratio, catch rate, growth rate, EV yield, egg groups, the full evolution tree with methods,
  type weaknesses and resistances, Smogon/Showdown tier and other forms (`shiny: True` for the shiny sprite).
  `/dex` shows your seen/caught progress per generation, `/dexmissing` lists what you still need.
  Also `/move`, `/ability` and `/type`.
* **Individual Pokémon** have IVs, EVs, natures, abilities (1/50 chance of the hidden ability), gender, friendship,
  real growth-rate experience curves and real stats. Shinies are 1/4096 and use shiny sprites.
* **Showdown-accurate battles**: real base stats, ~830 moves with their real power, accuracy, PP, priority and effects,
  learnsets, the type chart, STAB, critical hits, stat stages, burn/paralysis/poison/toxic/sleep/freeze, confusion,
  flinching, protect, recoil/drain, multi-hit moves, weather and many common abilities (Intimidate, Levitate, Sturdy,
  Huge Power, Adaptability, Technician, Multiscale, absorb abilities…). `/battle level:` sets every Pokémon to Lv 5/50/100.
* **Wild battles**: weaken a wild Pokémon and throw balls from your bag, using the Gen 3/4 catch formula (HP and status matter).
* **Progression**: Pokémon gain experience and EVs from battles, learn moves as they level up, and evolve:
  automatically for level evolutions, or with `/evolve` for stones, trade items, friendship and special methods.
  `/learn` teaches level-up moves for free and TM/tutor/egg moves for BP.
* **Held items and berries**: `/hold` and `/takeitem`. Leftovers, Life Orb, Choice Band/Specs/Scarf, Focus Sash,
  Assault Vest, Eviolite, Rocky Helmet, Air Balloon, type-boosting items, Sitrus/Lum/pinch berries and more work in battle.
  Wild Pokémon sometimes hold one. Berries used up in wild and gym battles are gone; PvP battles give them back.
* **Rarer spawns**: wild Pokémon are rolled by rarity (common → mythical, legendaries about 1 in 200),
  weighted by the channel's biome and by day/night in the server's time zone (more Dark and Ghost types at night).
* **Battle pictures**: every battle message shows both Pokémon on the field with HP bars, status, Mega and Tera
  markers. Sprites are downloaded once and kept in `data/sprite_cache/`. Without the Attach Files permission
  battles carry on as text.
* **Mega Evolution, Z-Moves and Terastallizing**: once per battle each. Hold the right Mega Stone (49 Mega Stones,
  plus the Red and Blue Orbs for Primal Groudon and Kyogre), a Z-Crystal for a Z-Move, and every Pokémon has a
  Tera Type (`/teratype` changes it with a Tera Shard). Turn them on with the buttons in the move menu.
  Gym leaders and the Elite Four use them too.
* **Auction house**: `/auction sell` lists a Pokémon or items with a starting bid, an optional Buy Now price and a
  length (1 hour to 2 days). The lot and every bid are held by Mew, outbid players get their BP back right away, a
  bid in the last 2 minutes extends the auction, and the seller pays a 5% fee. `/auction list` shows what's up.
* **Trading**: `/trade @user` opens a trade window. Both sides offer a Pokémon and/or BP and both have to confirm.
  Trade evolutions (Kadabra, Haunter, Onix with a Metal Coat, Karrablast ↔ Shelmet…) happen on arrival.
* **Daily rewards and quests**: `/daily` gives BP, balls and a berry, more for longer streaks. `/quests` shows three
  daily and two weekly quests (catch, battle, evolve, chat, train, trade…) with a button to claim rewards.
* **Gyms and the Elite Four**: `/gym challenge` battles eight AI gym leaders in order for badges, then the four
  Elite Four members and the Champion back to back (a loss sends you back to the start). Champions go in the Hall of Fame.
  `/gym list` shows your progress.
* **Ranked battles**: `/battle opponent: ranked: True` plays a Lv 50 battle with no bag items and updates both
  players' Elo rating (Poké / Great / Ultra / Master tiers). At most 3 rated games per pair a day.
  `/leaderboard` has ranked and badge boards.
* **Separate profiles per server** (optional, in `/setup` → Rewards). By default profiles are shared across servers.
* **Admin tools**: `/admin spawn` for server managers; `/admin givebp|giveitem|givepokemon|save|shutdown|sync` for bot
  owners only, or for server admins when the server keeps its own profiles. Add owners with the `BOT_OWNERS` environment variable.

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

#### 3.1.0

* Battle pictures with both Pokémon, HP bars and markers
* Mega Evolution, Primal Reversion, Z-Moves and Terastallizing; 49 Mega Stones, 18 Z-Crystals and Tera Shards
  in the shop; `/teratype`; gym leaders and the Elite Four use them
* Auction house: `/auction sell`, `/auction list`, bidding, Buy Now
* Every Mew channel gets an intro message; **Post Guides** posts or refreshes them
* Quick Setup also creates gym, leaderboard and auction house channels; new **Hubs** page in `/setup`;
  a live leaderboard message that updates itself

#### 3.0.0

* `/invite` gives a link to add Mew to another server
* Buttons keep working after a restart: battles, wild Pokémon, challenges and trades are saved and restored
* Storage moved from JSON files to SQLite (old files are imported automatically)
* Automated tests and a GitHub Actions workflow
* `/trade` with offers and two-sided confirmation, including trade evolutions
* Held items and berries in battle; `/hold`, `/takeitem`; 51 new items in the shop
* `/daily` with streaks; daily and weekly `/quests`
* Rarity-weighted spawns with channel biomes and day/night
* Eight gym leaders, the Elite Four and a Champion with badges and a Hall of Fame
* Ranked PvP with Elo ratings, tiers and a ranked leaderboard
* `/setup` pages for spawn cooldown, a ping role for rare spawns, time zone, biomes, BP per message and per-server profiles

#### 2.0.0

* Every command is now a slash command (with autocomplete); the old `!` prefix commands are gone
* `/setup` dashboard: Quick Setup creates channels, dropdowns choose spawn/battle channels and spawn rate, per-server settings
* Battles, wild encounters and the egg timer use buttons instead of reactions; private move menus; challenges must be accepted
* Wild Pokémon flee after 10 minutes; no more server-specific custom emoji needed
* No privileged intents required; welcome message on joining a server points admins to `/setup`
* Economy admin commands restricted to bot owners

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

