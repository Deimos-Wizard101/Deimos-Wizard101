## [Discord](https://discord.gg/59UrPJwYDm)

# Tutorial
## Instructions
1. Be sure all your clients are logged onto the desired wizard.
2. Run the ```Deimos.exe``` by double clicking it.

### macOS (Apple Silicon)

From the checkout, run `nix run`. Nix builds the Python environment and the
signed native host needed to hook the game.

Without Nix, install Python 3.13, Rust/Cargo and the Xcode command line tools,
then run `python3.13 scripts/macos/run.py`. This creates `.venv-macos`, builds
the native extensions and starts Deimos. After updating the checkout, use
`python3.13 scripts/macos/run.py --setup` to refresh dependencies. Once set up,
`.venv-macos/bin/python3 Deimos.py` also works; it enters the signed host
automatically.

Wizard101 bundles in `/Applications` or `~/Applications` and their bottles in
Application Support are detected automatically. A custom location can be selected
in the Launcher settings. Grant Deimos Input Monitoring and Accessibility when
macOS requests them for hotkeys and mouse input.

## Hotkeys
- Look in ```Deimos-config.ini``` to see what hotkeys are mapped.
- Any change to the config will require a restart of the tool.
- Refer to the discord server's reference channel for proper key names, they are case sensitive.
### Hotkey List
- X Press to all clients (`X` key by default)
- Sync XYZ of all clients (syncs client positions with selected client, `F8` by default)
- Navmap quest TP (selected client, `F7` by default)
- Navmap quest TP for all clients. Which client the teleport obeys varies depending on the scenario. (`F6` by default)
- Toggle speed multiplier (`F5` by default)
- Kill Deimos (`F9` by default)
- Toggle auto combat (`NINE` by default)
- Auto dialogue (`F4` by default)
- Auto questing (`F3` by default)
- Auto sigil (`F2` by default)
- Freecam (`F1` by default)
- TP to freecam position (`Shift + Freecam` Key by default)

## Pirate101

Deimos can also launch and hook Pirate101 clients. The Pirate side lives in
`libs/piratepacer/`, a standalone library that is to Pirate101 what wizwalker
is to Wizard101: it sits directly on zhol and never imports wizwalker.

- **Switching games**: the buttons in the title bar set which game Deimos works
  on, and it starts in the one used last. Only the tabs, hotkeys and settings
  that work in that game are shown, and buttons and hotkeys act on its clients
  only. Whatever is already running for the other game keeps running. What
  belongs to which game is listed in `src/game_mode.py`.
- **Launching**: *Launch & Login* launches the selected game. Accounts are shared;
  one in use in the other game is marked, e.g. `(Pirate101 - p1)`, and can't be
  launched. Clients that Deimos did not launch itself are matched by account ID.
  The Pirate101
  install is auto-detected from Steam (override under the Launcher settings
  gear, *Pirate101 Path*). Both games log in through memory, so credentials
  never reach the command line: Wizard101 through its command dispatcher,
  Pirate101 through its console command executor, which parses
  `Login <user> <password>` and calls the handler the client registered.
- **Hooking**: running Pirate101 clients show up in the Client Manager as
  `Pirate101 (<handle>)` and can be hooked like Wizard101 ones. Hooks are
  signature-based 32-bit code caves installed through zhol.
- **Features** available on Pirate101 clients: speed multiplier, XYZ sync,
  quest teleport / mass quest teleport, freecam and *TP to freecam position*,
  client resizing, Auto Dialogue and No Drops (hotkeys and the Hotkeys tab
  buttons). Freecam flips the client's *own* free camera rather than rebuilding
  camera switching. Auto Dialogue declines optional quests unless side quests
  are on, and leaves prompts that charge gold to the player.
  It also dismisses the pages about a new companion, power, talent, potion or ship, and
  warnings that only have an OK button, like a full bank. No Drops hides the
  popups and chat lines for items received; the items still arrive. Auto Combat
  gives orders to every unit you command. It plays for the fight's objectives first:
  the enemies to defeat, and the allies to keep alive. Enemies that come back as two
  weaker ones, like the Hydra's heads, are spared unless an objective asks for them.
  Objectives it does not know, like holding tiles, are warned about in the log. Between fights it takes the companions
  that fight next off bed rest, wounded or not (a setting, on by default). Another
  setting, also on by default, reorders them so that the best ones for the quest's
  enemy come first, going by the stats in the game's files, by how likely each is to fall with the health its
  wounds leave it, and by how much room the board gives; the log has your order from
  before. A third does the same for your powers, as the game deals those in the lowest
  slots earlier. Combat/Ship Speedup plays fights back
  faster (set how much in the settings) by changing the zone's own time multiplier,
  and only while a fight plays out, not while planning, and
  while you are sailing. Auto Chest opens the chests a fight leaves for you, and
  holds Auto Questing back until it has. Auto Wisps picks up health and mana wisps
  when you are below 90%, keeping clear of enemies that would pull you into a fight
  (enemy ships only count while yours is below half health). Auto Potion drinks one
  between fights when you are below 55% health; it does not buy any. Anti AFK steps a little aside
  and back when the character has not moved for 5 minutes. The Camera, Dev Utils and
  Flythrough tabs, drop logging and rich presence work as on Wizard101.
- **Auto Questing** follows the quest arrow and does what is there: talks,
  collects, walks into enemies, or fires the ship's broadside powers as they come
  off cooldown. While all of them cool down it leaves the wheel to clear the tokens
  on your deck (fire, ice, repair and so on), then goes back.
  It only goes after the enemies the goal names,
  which it looks up in the game's files once per game version. Turn on Auto Combat too, or it waits for you in every fight.
  At a dungeon's sigil it picks "Resume" (or "Enter Now", unless that would
  lose the progress in another dungeon) and waits for the countdown.
  When the goal is outside the dungeon it says yes to leaving.
  After a defeat, on land or at sea, it heals at the life fountain of the zone you wake
  up in. It anchors a damaged ship in a windlane, away from enemy ships, to repair itself
  (two to four minutes) before sailing on, and
  stops after losing the same quest's ship fight three times: that needs a better ship.
  Optional quests are declined unless side quests are on.
- **Auto Sigil**: stand at a dungeon's sigil and turn it on. It enters, and if your
  quest moves on it follows the quest until it leads back out; otherwise it defeats
  the enemies near the entrance and leaves. Then it goes again. Every client farms
  on its own, there is no leader. Without an active quest it looks for the way out
  behind where you came in. It drinks a potion before going in when you are hurt and
  the setting to use potions is on.
- **Patch Game Files On Launch** checks the install against Pirate101's own file
  list. The server refuses to send files to anything but the official launcher, so
  out-of-date files are only reported; run the launcher once to update them.
- **Never pass `WorldBuilder`, or anything else touching the CSR tooling, to a
  Pirate101 client.** Loading `CSR.wad`, or sending the server the messages it
  unlocks, gets the account banned automatically.
- **After a Pirate101 patch**: `python scripts/tests/test_pirate101_signatures.py`
  checks every signature -- piratepacer's hooks and camera, wizlaunch's login --
  against the installed `Bin/Pirate.exe` without launching the game. `python scripts/pirate101_type_dump.py` (with a client
  running) writes a wiztype-style type dump to piratepacer's cache folder,
  which `piratepacer/objects.py` picks up automatically for member offsets.

### Pirate101 playstyles

Auto Combat follows a playstyle, set in the Combat tab. Without one it uses the
built-in default, `DEFAULT` in WizSprinter's `pirate_combat/playstyle.py`, which is written in the same
language; anything your own leaves open is as it is there.

```
### p1
avoid any<riposte>

## me
{1} The Big Guns @ boss | Mojo Storm
?(self.health < 40%) Jobu's Kiss @ weakest enemy
auto

## Old Scratch
never Doom Mojo!
{1} Cadaver's Chanty
auto

## any<swashbuckler>
avoid any<dodge > self.accuracy>
style aggressive
```

- `### p1` starts a client's part of the file, as for Wizard101. `##` starts a
  section for a unit: `me`, a name, or `any<...>`. A name goes before a filter, the
  first filter that fits is used, and `## default` is for everyone else. Lines above
  the first section apply to every unit, except rules, which go to `default`.
- Rules are tried from top to bottom every turn, and `|` separates choices within
  one. The first that can legally be used is, however bad `auto` thinks it is; if
  none can, `auto` decides. `attack` and `any<...>` skip orders that would achieve
  nothing, such as healing someone unhurt. `{1}` limits a line to one turn, `?(...)` to when a
  condition holds, with `&&` between several.
- Actions: a power by the name the game shows, `attack`, `move`, `pass`, `auto`, or
  `any<...>` of `damage`, `aoe`, `heal`, `drain`, `buff`, `debuff`, `shield`, `hide`,
  `summon`, `melee`, `ranged`, `magic`, `power`, `attack`.
- Targets follow `@`, in order of preference: `self`, `me`, `ally`, `enemy`, a rank, a
  name or `any<...>`, optionally after `weakest`, `strongest`, `nearest`, `furthest`
  or `best`. `move @ away` retreats, and teleports such as Shadow Step
  take the same targets as `move`. Traps and barricades go as
  close to the target as they can.
- `any<...>` for units takes a class (`witchdoctor`, `swashbuckler`, `musketeer`,
  `buccaneer`, `privateer`), a rank (`mook`, `regular`, `elite`, `boss`, `companion`,
  `mercenary`, `player`, `pet`, `summon`), `enemy`, `ally`, an epic talent, or a
  comparison such as `dodge > 150`, `riposte >= 2` or `dodge > self.accuracy`. Join
  them with `&`, and put `not` in front to reverse one.
- Stats: `health` (also as a percentage), `level`, `accuracy`, `dodge`, `armor`,
  `resist`, `will`, `strength`, `agility`, `damage`, `spell power`, `range`,
  `movement`, `crit`, `penetration`, `adjacent` (enemies next to it), `distance`.
- Conditions start with `self`, `me`, `target`, `boss` or another unit, `any(enemies)`,
  `all(allies)`, `avg(...)`, `enemies.count`, `any<...>.count`, `fight.turn` or
  `fight.quiet` (turns without an attack).
- `avoid` makes enemies a last resort: not attacked or walked up to while there is
  anything else to do. `never` forbids a power or kind of action altogether.
- `style` is `balanced`, `aggressive` or `careful`: sets of weights `auto` ranks orders
  by. `weigh exposure 0.2` changes one (`weigh objective` is how much more the units an
  objective is about count than others), and `## style name` followed by `weigh` lines
  defines your own.

## Important
- Don't bug the community or myself for when updates are coming. This is a free tool and will stay that way.
- There's also more advanced features in the GUI that are difficult to explain in writing. Those are intended for more advanced users and/or script developers. No support will be provided on them.
- Additionally, minimal support will be provided on auto questing and auto sigil. This is highly generalized code by design and it is impossible to fix every issue or every circumstance.

## Other
The GUI also has a bot creator and flythrough creator. Information on these systems are in the bots/flythroughs channels of the Deimos discord server, or the [wiki](https://github.org/Deimos-Wizard101/Deimos-Wizard101/wiki).
