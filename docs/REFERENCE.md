# Keys and features of the mod

This page describes every key and feature of the mod in full. If you are new to the game, start with the [tutorial](../tutorial.md), which teaches the same things one flight at a time.

## Contents

1. [Preset keys](#preset-keys)
2. [Cockpit panels](#cockpit-panels)
3. [Options of the game](#options-of-the-game)
4. [Ship dashboard](#ship-dashboard)
5. [Left Alt keys](#left-alt-keys)
6. [Global keys](#global-keys)
7. [Beacon sounds](#beacon-sounds)
8. [Prompts of the ship](#prompts-of-the-ship)
9. [Object list](#object-list)
10. [Synthesis](#synthesis)
11. [Finding a place on the Navigation tab](#finding-a-place-on-the-navigation-tab)
12. [Navigation details line by line](#navigation-details-line-by-line)
13. [Reading a mission](#reading-a-mission)
14. [Buying and selling goods](#buying-and-selling-goods)
15. [Fitting modules to the ship](#fitting-modules-to-the-ship)
16. [Galaxy map and system map](#galaxy-map-and-system-map)
17. [Arrival at a star](#arrival-at-a-star)
18. [Supercruise by hand](#supercruise-by-hand)
19. [A planet or star in the way](#a-planet-or-star-in-the-way)
20. [Around a planet](#around-a-planet)
21. [Landing on open ground](#landing-on-open-ground)
22. [Driving an SRV](#driving-an-srv)
23. [Docking](#docking)
24. [Obstacles](#obstacles)
25. [Interdictions](#interdictions)
26. [Fire groups](#fire-groups)
27. [Weapon range and the lock tone](#weapon-range-and-the-lock-tone)
28. [Combat](#combat)
29. [Full Spectrum Scanner](#full-spectrum-scanner)

## Preset keys

These are the keys of the `EliteAccessKeyboard` preset, which you apply on the **Mod** tab of the mod's launcher. It backs up your keys and does not touch the game's installation. It keeps what you have set on a stick, throttle or gamepad, including reversed directions, dead zones and the throttle range. The game stores two inputs for each action, so the preset's key takes the first place and your button the second. If you had two buttons on the same action, the launcher names the action whose second button was replaced. Each time you apply the preset, a copy of the old file is saved in the game's `Bindings` folder, with a name ending in `.bak`.

The preset does not change your keys on foot. If you use one of the game's built-in layouts there, its keys are copied into the preset, and the game then uses the preset for all four groups of controls, which are general, ship, SRV and on foot. Programs such as EDCoPilot look for a layout file in the `Bindings` folder, and a built-in layout has none there. If you have your own layout on foot, the game keeps using it.

If EDCoPilot says that it can't find your key binds file, or that keys are missing although they are set, close the game, apply the preset again and restart EDCoPilot. Applying it sets the keyboard keys for general, ship and SRV back to those of the preset. EDCoPilot may then warn that the menus and the galaxy map camera share `W`, `A`, `S` and `D`. To make it use the arrow keys in menus, close EDCoPilot and set `BindFavorsPrimaryMapping` to `0` in its `EDCoPilot.ini` file.

To add a stick, see [Use a flight stick](../tutorial.md#use-a-flight-stick) in the tutorial.

- **Right-Hand 3-Axis Rotation (no mouse drift):** `K` Pitch Up, `I` Pitch Down (as on a flight stick, the lower key pulls the nose up), `J` Yaw Left, `L` Yaw Right, `U` Roll Left, `O` Roll Right.
- **Left-Hand 3-Axis Thrust & Throttle:** `W`/`S` throttle up/down, `A`/`D` lateral thrust left/right, `R`/`F` vertical thrust up/down, `X` 0% Stop, `Tab` Engine Boost; throttle presets on `Shift+1` (25%), `Shift+2` (50%), `Shift+3` (75% Supercruise 7-second deceleration), `Shift+4` (100%).
- **Weapons, Targeting & Defense:** `Space` Primary Fire / Scan, `B` Secondary Fire, `T` Target Ahead, `H` Highest Threat, `,` / `.` Cycle Hostiles, `G` / `Shift+G` Cycle Ships, `Y` / `Shift+Y` Subsystems, `N` / `Shift+N` Fire Groups; defense keys on `Shift+X` Heat Sink, `Shift+C` Chaff, `Shift+V` Shield Cell, `Shift+B` ECM, `Ctrl+B` Scan Neutraliser.
- **Navigation & Ship Toggles (right-hand toggles on `Left Ctrl` to avoid combat `Shift` conflicts):** `Ctrl+J` Frame Shift Drive (Jump / Supercruise), `Ctrl+H` Supercruise only (and SRV Recall/Dismiss Ship), `Ctrl+K` Target Next System in Route, `Ctrl+L` Landing Gear, `Ctrl+U` Hardpoints (and SRV Turret), `Ctrl+O` new Codex discovery (only while its message is on the screen); left-hand toggles `Shift+;` Cargo Scoop, `Shift+M` Combat/Analysis HUD Mode, `Shift+Z` Flight/Drive Assist, `Shift+Delete` Silent Running; maps on `` ` `` (grave) Galaxy Map and `F8` System Map; `Z` Previous Page.
- **Safety, SRV & NVDA Protection:** Unbinds **Jettison All Cargo**, bare `Left Shift`, and visual-only lights/night-vision keys that conflict with NVDA (`Insert` and Numpad), disables mouse drift, aligns SRV driving to `W`/`S`/`A`/`D` with `K`/`I` air pitch up/down, `F` vertical thrusters, `R` reverse, `N` / `Shift+N` fire groups, `Shift+M` Combat/Analysis HUD Mode, and `I`/`K`/`J`/`L` turret aim, sets FSS keys (`Space` scan, `E`/`Q` zoom, camera down `I`, up `K`, left `J`, right `L`) and DSS keys (`Space` fires a probe, `I`/`K`/`J`/`L` aim, `V` switches between the front and back of the planet), and moves fighter orders onto `Ctrl+5` through `Ctrl+-`.

## Cockpit panels

- `1`: **External Panel** (Navigation, Transactions/Missions, Contacts).
- `2`: **Comms Panel** (Chat, Inbox, Social).
- `3`: **Role Panel** (Helm, SRV, Fighters).
- `4`: **Internal Panel** (Home, Modules, Fire Groups, Ship, Inventory/Cargo, Status).
- Inside panels: `Q`/`E` switch top tabs, Arrow keys move focus, `Space`/`Enter` selects, `Backspace`/`Escape` goes back.

## Options of the game

Some rows in the game's options hold further settings, and the mod says "collapsed" or "expanded" on them. `=` (Equals) opens and closes such a row. Under **Audio**, for example, it opens **Voice Volume**, and the rows below it then set the voices of the ship, the suit and other pilots one by one. The mod says the state on the button of the row and leaves it out on the slider.

A list to choose from, such as **Optimise For**, also says "collapsed". `Space` opens that one.

`=` is the game's own default for the control **UI Nested Toggle**, and the preset keeps it.

## Ship dashboard

- Press `/` (or Numpad `/`) to open the dashboard; press `Escape` or `/` to close.
- Use Left/Right arrows for categories, Up/Down arrows for items, and `Enter`/`Space` to hear details or trigger a ship control (landing gear, cargo scoop, hardpoints, FSD, power pips, lights, panel shortcuts, and more). While you browse, a long list of modules, cargo or missions names the first few and then says how many are left, such as "and 3 more". `Enter` reads the whole list.
- **Missions** in the dashboard also lists missions that were offered to you, apart from the ones you accepted, as in "No active missions. 1 mission offer: Grain x48". `Enter` adds the reward and the destination, which is the place you go to after you have accepted the mission.
- Single-letter quick-read keys inside the dashboard: `F` Fuel, `S` Shields, `H` Hull & Heat, `P` Power Pips, `G` Ship Systems, `T` Target, `N` Navigation & FSD, `L` Location & Docking, `C` Cargo, `M` Missions, `W` Warnings, `R` Recent Comms, `A` Coordinates, `I` or `K` Help.

## Left Alt keys

Always use **Left Alt** so Right Alt (language/IME key) is never affected:

1. `Left Alt + S`: Speed, throttle gauge, and proximity warning (`PROX`).
2. `Left Alt + D`: Where you are heading. For a place in this system, its distance and, in Supercruise, the seconds at current speed and "Supercruise Assist active" while it flies for you, or "Supercruise Assist waiting" while it is switched on but does not fly. The mod adds the reason the screen gives. "Align with target destination" means that you have to point the ship more exactly, and the beacon helps with that. "Move to obtain line of sight to target" means that something, such as a planet, is between you and the destination, so fly to one side first. For another star system, "Next jump" with its name and distance. An object you have only selected nearby is read by `Left Alt + T`.
3. `Left Alt + H`: Shields, hull, and heat.
4. `Left Alt + V`: One-line flight summary.
5. `Left Alt + C`: Toggle 3D compass / cargo-scoop audio beacon. It is on from your first launch in each session. It leads to your target if you have one, such as a ship, a station or a signal, and otherwise to your destination. When the target is cleared or destroyed, it goes back to the destination. While your FSD charges it leads to the destination, and you get the spoken directions and the help with lining up even if a hostile ship is still targeted. The station you landed at is often still your target after you undock, so the beacon points back at it until you clear the target or your FSD charges. In Supercruise only a targeted ship takes the beacon. When the beacon starts pointing at something else, you hear one short line, such as "Beacon on target", "Beacon on next jump, Wolfsegen" or "Beacon on Archias Port". After a detour the line is part of "Path clear". The beacon never picks a ship itself. It is silent while you have picked nothing and have no destination, and while the docking computer launches or docks the ship. After a take-off from a planet your destination can lie below the ground, so climb first and follow the beacon once you are in supercruise.
6. `Left Alt + G`: Which way to turn, and how far, to face what the beacon leads to. `Left Alt + T` reads your target, and `Left Alt + D` says what the destination is.
7. `Left Alt + R`: The plotted route between stars and whether you can jump. It reads the current system, fuel %, the end of the route with the number of jumps (and the station, settlement or planet there, if you plotted to one), the next jump (including whether the star is scoopable), and any FSD blockers (landing gear, cargo scoop, hardpoints, mass-lock, cooldown). It does not name your destination, because `Left Alt + D` does. The two can differ, because the game keeps a route when you pick a destination in the current system. In an SRV the key plans a way around steep ground, as [Driving an SRV](#driving-an-srv) explains.
8. `Left Alt + M`: Recent ship computer messages and damaged or offline module alerts.
9. `Left Alt + O`: Active objectives and mission prompts.
10. `Left Alt + P`: How the ship is near a planet: altitude, nose, tilt of the wings, landing guide, heading, and gravity. The nose is given in degrees above or below the horizon, which means the same whether the ship is upright or upside down. Above orbital cruise the game hides both, so the mod works them out from where the scanner shows the planet. With the nose steeper than 70 degrees you hear "tilt not clear", and "nose and tilt not shown yet" when the scanner gives nothing. Nose, tilt, and heading are not spoken by themselves. Only being upside down is.
11. `Left Alt + A`: Toggle the horizon sounds near a planet: a tone while the ship is upside down, and a chime when it is level again.
12. `Left Alt + L`: How the ship lies above the landing pad once docking is granted, inside stations and on exterior pads. Over open ground on a planet it says whether you can land there, as described under [Landing on open ground](#landing-on-open-ground).
13. `Left Alt + T`: Target (name, distance, and shields, hull and subsystem for a ship) and weapon/hardpoint/fire-group status. "Weapons charge 40%" is how full the bar next to "Wep" is. When it runs empty, the guns stop for a while with "thermal overload", and more power for the weapons fills it faster. When the scan of a targeted ship is finished, the mod says without a key press the name from the target panel, the pilot's rank, the bounty if there is one, and then the status from the target panel, such as "Clean", "Wanted" or "Warrant". A ship you have scanned before says it again when you target it. Until a ship is identified, you hear its type in place of the name.
14. `Left Alt + B`: Nearby stars/bodies and 3D radar contacts summary (hostiles, armed ships, locked target, nearest contact).
15. `Left Alt + F`: Nearest star neutral 3D bearing (matching `Left Alt + G` degrees) with hazard-zone status, heat, fuel, scoopable star class, and active scoop rate.
16. `Left Alt + E`: Hostile ship count and nearest hostile neutral 3D bearing, distance (`m`/`km` in normal space), closing/opening cue, and lock status (or armed ships separately when no hostiles are present).
17. `Left Alt + Q`: Moves the beacon between your target and your destination. You hear "Beacon on destination, Mawson Dock" or "Beacon on target, Dimery Prospect". It changes neither of them. This helps after a launch, because the game keeps the station you have just left targeted until you enter supercruise. An object you track with `Home` counts as a target here. When you target or track something new, the beacon goes to that.
18. `Left Alt + N`: Finds flat ground to land on and lets the beacon lead you there, as described under [Finding flat ground](#finding-flat-ground). In the SRV it leads to [a place with a clear shot](#a-place-with-a-clear-shot).

### Stick buttons for these keys

A button of a flight stick can do what a `Left Alt` letter key does, while the game is in front. Close the mod's launcher and add the button to `runtime/launcher-settings.json`. The launcher has no page for this yet.

```json
"stick_keys": {"231D0201:4": "t"}
```

`231D0201` is the name of the stick in the game's bindings file, `4` is the number of the button, and `t` stands for `Left Alt + T`. Only the first 32 buttons can be used, and only on sticks whose name is such an eight-digit number. This was built for one VKB stick.

## Global keys

- `Ctrl + Alt + F9`: Accessibility help. On a screen with more to read, it first says how many lines `Left Alt + Down Arrow` has there.
- `Ctrl + Alt + F10`: Repeat last announcement.
- `Ctrl + Alt + F11`: Switch speech verbosity (quiet, normal, verbose).
- `Ctrl + Alt + F12`: Stop the mod while keeping Elite Dangerous running.

## Beacon sounds

The beacon is on from the first launch in each session, and `Left Alt + C` switches it off and on. It ticks from the direction of your target, or of your destination if nothing is targeted. The kind of tick tells you what to do.

- **Two quick rising notes:** the destination is above your nose. Pitch up.
- **A lower ping:** it is below your nose. Pitch down.
- **A hollow "beep beep":** the height is right. Turn left or right, towards the sound. This one keeps the same pace.
- **A short, rough buzz:** it is behind you. The tick after the buzz says whether it is also above or below. A buzz alone means either way will bring you round.
- The above and below ticks go from about one a second to 20 a second as you near the right height. When you are lined up dead ahead, a rising two-tone chime plays and the beacon goes quiet. In supercruise you have to be within 4 degrees for the chime, which is close enough for Supercruise Assist to take over, and the ticks come back beyond 5 degrees.
- In combat the beacon follows your targeted ship with the same sounds. When your gun locks on and the ship is in its range, a steady tone replaces them until the gun lets go. The tone comes from the ship's side, and the above and below ticks carry on softly under it. It gets louder as your hits get stronger, as [Weapon range and the lock tone](#weapon-range-and-the-lock-tone) explains.

## Prompts of the ship

The cockpit display has a line in the middle that says what the ship is waiting for. The mod reads it in the game's own words when it stays for a second.

- "Throttle up to engage" means that the drive is charged and the ship is too slow.
- "Waiting in queue" means that the station lets other ships go first.
- "Slow down for auto dock" means that you are too fast for the docking computer.

## Object list

The object list has everything a sighted pilot can notice around the ship. That is what the scanner shows, such as ships, stations, wakes, canisters, mining fragments and limpets, and the rocks of a ring, which the scanner never shows. Most things have the name that the game gives them, such as "High Energy FSD Wake" or "Canister (Gold)", and stations are called by their own name. Once you have scanned a ship to the end, you also hear its pilot, as in "Viper Mk IV, Joe O'Byrne, 1.4 km, ahead". A ship that another player flies is called "Eagle, player" without a scan, because the radar shows sighted pilots the same with a hollow mark. In supercruise the list has the ships on the scanner and the stars, planets and moons that the scanner marks, as in "Sharur A 4, planet, 634 light seconds, ahead". Distances are in light seconds, or in megameters when something is close. In a system without population, a planet or moon that you have not scanned is listed without its name. It works on game version 4.5.0.2, while no panel is open.

1. `Page Down` and `Page Up`: Next and previous object, nearest first. You hear what it is, how far away it is and roughly where, such as "Large rock, 800 m, ahead, right and above, 2 of 14". A rock that your ship has mined out is called "Depleted large rock". So is one that was already empty when you hit it, once the game has told you.
2. `Ctrl + Page Down` and `Ctrl + Page Up`: Next and previous category. Empty ones are skipped. **Ships in combat** has every ship that another ship hit in the last 20 seconds, and the ones that hit it. Ships hit by police come first, and then the others by distance. There you also hear whom a ship fights, as in "Cobra Mk III, hit by police, 2.4 km, ahead". A ship that defends itself is in there too, so scan it before you shoot. The same ships are still in **Hostile ships** or **Other ships**.
3. `Shift + Page Down` and `Shift + Page Up`: Shorter and longer range. The steps are 1, 3 and 10 km and everything, and in supercruise 10, 100 and 1,000 light seconds and everything.
4. `Home`: Track the object with the beacon. Press it again on the same object to stop.
5. `End`: How far away the tracked object is, and roughly where.

The beacon is always on the last thing you picked. Targeting something in the game ends the tracking, and so do charging the Frame Shift Drive, docking, and going into or out of supercruise. During an interdiction the beacon leads to the escape vector. When the tracked object is gone, you hear that it is lost and what the beacon is on now. When the scanner can't be read for a few seconds, the beacon goes quiet and you hear "No scanner reading". It comes back by itself. Tracking does not target anything in the game.

The order stays the same while you step through the list, and is sorted again after 5 seconds without a key. The distance to a rock is an estimate of the distance to its surface. Rocks more than 10 km away are left out. In the cockpit these keys no longer change the range of the scanner display.

When you track a canister, a material or a mining fragment and the cargo scoop is out, the beacon leads the scoop to it. The scoop sits under the ship, so the cargo then passes a little below the nose. With the scoop in, the beacon leads the nose as for everything else. A chime and silence mean that you will catch it if you fly straight on.

## Synthesis

**Synthesis** makes ammunition, fuel and other supplies out of materials you collected. Open the Internal Panel with `4`, press `E` until you hear "Inventory", and choose **Synthesis**.

1. Each row says which versions you have the materials for, such as "Basic available", or "unavailable".
2. `Space` opens a window about the recipe. Go to the part above **Back** to hear one version with everything it needs. "Carbon: 0 of 1" means that it takes one carbon and you have none. `E` and `Q` change between the Basic, Standard and Premium versions.
3. `Left Alt + Down Arrow` reads the same facts one at a time, and then what the recipe is for.

## Finding a place on the Navigation tab

The Navigation tab of the External Panel can have more than 100 rows. A search takes you to the one you want.

1. Open the panel with `1` and go to any row of the Navigation tab.
2. Press `Ctrl + F`. You hear "Search". The game gets none of the letters you type from here on.
3. Type a part of the name. After a short pause you hear the first match with its kind, its distance and how many matches there are, such as "Stephens Terminal, outpost, 601 light seconds, 1 of 3". `Backspace` takes back a letter.
4. `Down Arrow` and `Up Arrow` go through the matches only.
5. `Enter` moves the focus of the game to that row and opens its Details window. You hear the name and then "Lock destination". The mod presses neither this button nor **Supercruise Assist** next to it. You choose with `Space`, or go back with `Backspace`.

`Escape` closes the search. While the focus is moving, any key stops it, and you hear where it stopped.

- "extra" finds every Resource Extraction Site, and "extra high" starts with the ones marked "[High]". Capitals, apostrophes and brackets don't matter.
- You can also type a kind, such as "outpost", "settlement" or "carrier". "Mission" finds the places your missions lead to and the signals that belong to a mission, and "high security" the settlements that are guarded best.
- The rows change places while you fly. The search stays on the place you chose, wherever its row goes. Should another place open all the same, you hear "Careful, another place is open" with its name.
- Resource sites, beacons and other signals have a code in the list, and the mod takes their names from the game's journal. When nothing matches and the names of some rows are not known, it says how many.
- The search stays open while you are in another window.

A settlement says its size and its security, as in "Stephen Works, medium settlement, medium security". The game writes the size as one to three pluses after the name and draws the security as a shield. Without a plus the mod says only "settlement", and that is usually one or two buildings.

## Navigation details line by line

Opening an entry in the Navigation list reads its facts and description in full. To hear them again one at a time:

1. `Left Alt + Down Arrow`: Next line. A line is one fact, such as "Has Rings: Yes", or one sentence.
2. `Left Alt + Up Arrow`: Previous line.

If you rest on a screen for two seconds, the mod may say "Left Alt and Down Arrow for details". You hear this at most twice for each screen, and no more once you have used the keys there. In quiet mode it never comes.

The same keys work wherever a line ends with "and 5 more", for example on the cards of the Galaxy Map. The spoken line names the first few facts, and these keys read all of them from the top.

On the **Home** tab of the Internal Panel these keys read your name, your ranks, your balance, the rebuy cost, your notoriety and your ship, from any button. "Trade rank: Peddler, 97%" means that you are a Peddler and 97 percent of the way to the next rank. On the **Status** tab they read the page of **Finance**, **Permits** or **Reputation** while you are on its button. On the button of **System Factions** they read one line for each faction, and on a faction they read its facts one at a time, such as "Current States: Civil Unrest" or "Economy: Boom, rising". "None" means that nothing special is going on. On the **Modules** tab they read how much of the power is in use, and in the **Inventory** the cargo capacity or a note such as "No Materials".

**Engineers** on the Home tab is a list. Each row says the name, "locked" if you can't use the engineer yet, and what the engineer works on. The same keys read the page about the engineer, which is also one step to the right. "Unlock: Max Distance from Start, Current 12.0/300 Ly, 4%" is what you have to do and how far you are. A step that begins with "Not yet" has not happened, although the game writes it as if it had.

In the Codex, the first page of **Commander** has the ranks again and an overview of your career.

In the Shipyard they read what the screen shows about the ship you are on. You hear the size of landing pad it needs, its stats and its description, one line at a time. "More than your ship" compares a value with the ship you fly now. You do not have to open the details page of the game for this. A ship that you can't buy at this station has "unavailable" after its price, and the first line says why, such as "The vendor does not currently stock this ship."

When you buy a ship, a toggle decides what happens to the ship you fly now. Its name is the choice that is set, "Store current ship" or "Exchange current ship", and `Space` changes it. If you exchange the ship, it is traded in and lowers the price. The purchase button says the costs.

In the Codex, **Commander** and then **Stats** has 14 groups, such as **Balance** and **Combat**. The same keys read the numbers of the group you are on. **Session Log** is a list of what you did. `Space` opens an entry, and the mod says "open" on it. The same keys then read its details, which are also one step to the right. They stay on that entry until you open another one.

The **Knowledge Base** and the **Pilot's Handbook** are lists of topics, and each topic opens a list of articles. On a topic the same keys say what it is about, and on an article they read its text one sentence at a time. `Right Arrow` goes to the text and reads all of it in one go. One step further is **Play**, which starts the game's own audio for the article.

**Discoveries** in the Codex has three kinds of discoveries on one side and a map of the regions of the galaxy on the other. "Confirmed" and "reported" are the words of the game for its two counts. On the map you hear the name of the region, "your location" where you are now, and "selected" on the region that the counts belong to. `Space` selects a region and takes you to its counts, which begin with its name. When a window about one kind of star or planet is open, each variety is a row, and the same keys read its facts, such as where it was reported.

At the last or first line, the same line is read again. Focus stays on the pop-up's button, so `Space` still activates it. These two keys also read the open mission on the Mission Board, the goods in the Commodities Market, the modules in Outfitting and the summary on the Fire Groups tab, all described below. Everywhere else the game receives them.

## Contacts on the External Panel

The Contacts tab lists the ships and things around you. After the name you hear "friendly", "targeted" or a bounty if that applies. `Left Alt + Down Arrow` reads what the panel shows about the ship, which is its name and ID, faction, rank, bounty, hull and shield. "Unidentified Vessel" means that you have not scanned it yet. A ship that another player flies has "player" after its name, as in "Sidewinder, player".

## Starport Services

On the main screen of the starport services, `Left Alt + Down Arrow` reads what is shown around the buttons. You hear the station and its operational status, the faction with its state and influence, your local reputation, the landing pad, the state of your ship and your balance. A better reputation brings better missions. If the station does not operate normally, the mod says so when you open the screen.

## Contacts in a station

**Contacts** in the starport services is a list of people. The **Administrative Contact** handles fines, bounties and vouchers, and **Search and Rescue** takes things such as escape pods.

1. When you open one, you hear the greeting once. It is the only hint before you open anything, for example "It appears you have a fine that needs settling".
2. The focus is on **Back** or on a category. The categories are above **Back**. Each says its name, and "unavailable" if you have nothing for it.
3. `Space` opens a category. You then hear what is in it, such as "Tier 1 criminal records, Raven Corsairs: 1,000 Cr".
4. `Left Alt + Down Arrow` reads the greeting, the open page and your balance one line at a time.

The button **Clear all tier 1 records** pays your fines, and `Space` on a single fine pays that one. The game calls this "Redeem" and does not ask for confirmation.

**Universal Cartographics** buys what you scanned in other systems. Each row is a system with what its data is worth. "Too close to sell" means that the station is less than 20 light years from that system, so keep the data and sell it farther away. `Space` opens a system, and `Left Alt + Down Arrow` reads its stars and planets with their values. If your ship is destroyed, you lose the data you have not sold.

**Advanced Maintenance** in the starport services repairs single parts and restocks supplies. An open category says the most useful fact, such as "Ship Repairs, Repair All Structural Elements: 23 Cr" or "Refuel, Current fuel: 100%". `Left Alt + Down Arrow` reads the condition of every part, or the fuel and the jump range.

In the **Livery** a slot says its name and what is in it, such as "Vessel Voice, COVAS Verity". An item says "in use", "owned", or its price in Arx, which is bought with real money. `Left Alt + Down Arrow` also reads how many Arx you have.

## When your ship is destroyed

On the rebuy screen, `Left Alt + Down Arrow` reads every cost and warning one at a time. The mod says "Warning: permanent loss of current ship" on a choice that gives you a free Sidewinder or sells your ship. Nobody has compared this screen with the running game yet, so listen to all of it before you press `Space`.

## Reading a mission

In the list of the Mission Board, each mission says its name, destination, and reward. A mission with a warning icon says it right after the name, such as "wanted at destination", "high threat", "team mission" or "illegal". Press `Space` to open one.

On the mission's page, `Left Alt + Down Arrow` and `Left Alt + Up Arrow` read the whole mission one line at a time. You hear the tasks, the threat level, the time left, the place, the cargo, and the reward. This works from every button on the page, including **Accept Mission**. Missions without a reward, such as "Conflict Training Area", have no details panel to move to, so these keys are the only way to read them.

You load the goods of a delivery mission on the page **Mission Depot**. **Collect Items** says "Units in source depot 3/3" while all three units are still there, and "0/3" once you have loaded them. "Available Cargo Space" is how many more tons fit in your ship. At the destination the same page has **Deliver Items**, which says "Total units delivered 0/3" and how many of them you still carry. `Space` on either button leads to the amount, and the arrows on the button also read both places.

Someone can also offer you a mission while you fly. A few seconds after the offer arrives you hear "Mission offer: Grain x48, 233,883 credits". If you start the mod or the game while an offer is open, you hear it once more. In supercruise the game then says "Discovered mission related signal source", and the Navigation tab has a row "Mission: Unidentified signal source". Nobody has tried yet whether you accept the mission there.

## Buying and selling goods

The Commodities Market has a **Buy** tab with the goods this station sells, and a **Sell** tab with the goods it takes. The mod says the category when it changes, and then the item.

- On the **Buy** tab you hear "Scrap, buy for 111 credits, supply 9,572, profit 160". Supply is how many units the station has. Profit is what you would make on one unit at the galactic average price. The **Profit** button lets you compare with one station instead, and "no price to compare" then means that this station does not trade the item.
- On the **Sell** tab you hear "Coffee, sell for 1,743 credits, demand 205, profit 320, mission needs 2". Demand is how many units the station wants. "No real demand, sold here" means that the station sells the item itself and pays little for it. Goods on this tab are not for sale here. "Mission goods sell with care" means that you carry goods a mission needs, so do not sell them.

`Left Alt + Down Arrow` and `Left Alt + Up Arrow` read the details of the item one line at a time. Stations that sell it come first, such as "Produced By Matet, 12.58 light years, Coelho Station, costs 1,297 credits". Stations that buy it follow. This is how you find out where to buy goods for a mission.

Press `Space` on an item to open the window for buying or selling it.

1. The focus starts on the amount. `Right Arrow` and `Left Arrow` change it, and you hear the amount and the total, such as "1 of 2, 1,744 credits". When you sell, it also says what you make compared with the price you paid, such as "862 credits Profit".
2. `Down Arrow` moves to **Buy** or **Sell**, and `Space` confirms.
3. The right side of the window lists stations. "Stations that buy it" says what each one pays, and "Stations that sell it" says what each one charges. `Space` on a station shows it on the galaxy map. You don't need this side to buy or sell.

## Fitting modules to the ship

Outfitting is where you change the parts of your ship, which the game calls modules. The ship has a fixed number of slots, and each slot has a class, which is its size. A module fits into a slot of its own class or a larger one. In "2E" the number is the class of the module and the letter is its grade. A is the best, and later letters are lower. Most basic modules have an E, and some small weapons go down to G. "Pre-Engineered" means that the module was already improved before you buy it, and "modified" marks a stat that differs from the normal module.

Weapons also say how they are mounted. A gimballed gun turns a little towards the target by itself, a turreted gun turns all around, and a fixed gun shoots straight ahead.

**The slots of your ship:** The groups are on the left, such as **Hardpoints** for weapons and **Core Internal** for the parts every ship needs.

1. Move to a group with `Up Arrow` and `Down Arrow`. You hear "open" on the group whose slots are listed and "closed" on the others.
2. Press `Space` to open the group. The focus moves to its first slot. `Right Arrow` goes to the slots of the group that is already open.
3. A slot says its module first, such as "Power Plant (Loaned), 2E, class 2 slot". A free one says "Empty, class 1 slot". "Loaned" is on the free modules of the starter ship.
4. Press `Space` on an empty slot to open the shop for it.
5. Press `Space` on a slot with a module to open the window for that module. You hear its name once, and then only the buttons. **Replace module** opens the shop for this slot. Above it is a row of three buttons for selling, storing and swapping the module. `Up Arrow` goes there, and `Left Arrow` and `Right Arrow` move along the row. `Left Alt + Down Arrow` reads what the window says about the module.

**The shop:** You hear "Shop", the open group and the class of the slot you are filling. The kinds of modules are tiles in rows of four. `Left Arrow` and `Right Arrow` move along a row, and `Up Arrow` and `Down Arrow` jump to another row, so use left and right to hear them all. `Left Arrow` in the first column leaves the tiles for the groups of the shop, and `Right Arrow` goes back. "3 available for credits" is the number of different modules of that kind the station sells for credits, including those that do not fit your slot. "Available for Merc Coin" counts those that cost Merc Coins, which are a separate currency.

Press `Space` on a tile for its modules. Each says its class and grade, name, price, and whether it fits. `Space` on a module opens a window with **Buy and equip**, and nothing is bought until you press `Space` there. When the slot is not empty, the window also says which module is replaced, and whether it will be stored or sold. The toggle in the bottom row decides that. Its name is the choice that is set, "Store current module" or "Sell current module", and `Space` changes it.

`Left Alt + Down Arrow` and `Left Alt + Up Arrow` read the stats of the module one at a time, both on your ship and in the shop. "No stats shown yet" means that the game is still drawing them, so press the key again. In Outfitting these keys never move the focus. "Power draw" is what the module takes from the power plant.

In the shop the game compares each module with the one in your slot. A stat that differs says how, such as "Optimised mass: 585.0 t, higher, better" or "Power draw: 0.45MW, higher, worse". A stat without these words stays the same.

In the window with **Buy and equip**, `Left Alt + Down Arrow` reads what the purchase changes before you pay. After the name of the module you hear what changes on your ship, such as "Jump: Min 19.84, Current 27.24, Max 28.84Ly, higher, better", and then what changes on the module. The ship's part comes from the open page of Ship Specs, which is described below. The description, the cost and your balance follow.

**Stored modules:** A module you replace usually goes into storage, and the button **Stored modules** below the slots lists what is there. "Stored here" means that it is at this station. "1 slot compatible, 0 slots available" means that your ship has one slot for it and that this slot is taken. Press `Space` on a module to fit or sell it.

**Store Multiple**, below the groups of the stored modules, takes several modules out of the ship at once. `Space` on a group opens it. Every module inside says "selected" or "not selected". Nothing is stored until you press **Store**.

**Ship Specs:** This panel about the whole ship has four pages, and `C` and `Z` turn them. The mod reads each page when you turn it, and `Left Alt + Down Arrow` and `Left Alt + Up Arrow` read it again one fact at a time. General is already open when you enter Outfitting, and has speed, jump range and power. Capacity has mass, cargo and fuel, Offence has the weapons, and Defence has the shield and the armour.

The keys read the open page on the groups, on the kinds of modules in the shop, on empty slots and on the buttons. On a module they read the stats of that module. To read a page while you are on a module, turn to it with `C` or `Z`. The keys then read the page until you move the focus. On a module in the shop, the page shows your ship as it would be with that module, so you can hear what the purchase changes. Values that would change say "higher" or "lower", and "better" or "worse".

"Retracted" is the power in use with the weapons in, and "Deployed" with the weapons out. Keep both below the total power.

## Galaxy map and system map

- Press `` ` `` for the **Galaxy Map** or `F8` for the **System Map**. Both also work while you are docked. The System Map used to be on `\`, which the game ignores. If you still have that, apply the keyboard preset again.
- **Searching and Plotting Routes:**
  1. Move to the **Search** icon on the left bar and activate the search box. While the Galaxy Map (or Comms / any text input field) is open, the `/` dashboard pauses automatically so your keystrokes go straight into search.
  2. Type a system name (such as `Sharur` or `Matet`). The results appear below while you type. Move down to the one you want.
  3. Don't press `Space` or `Enter` on the result. That moves you onto the 3D map, where the arrow keys do nothing until you close the map. Press `Right Arrow` to **Next search result** and then `Space`.
  4. You are now on the card about the system. It reads the whole card. Any key stops it, and `Left Alt + Down Arrow` reads it line by line. `Right Arrow` goes to the buttons beside the card, such as **Plot route**. `Space` on **Powerplay Information**, **Constructions**, **Stored Ships** or **System Missions** opens another card, and the same keys read that one.
- **Browsing Map Modes & Filters:**
  - Open **Map Mode** on the left bar to filter by **Pilots' Federation**, **Allegiance**, **Economy**, **Star Type**, **User Data**, and more. Each button announces its label and current filter setting.
- **Moving the map itself:** On the 3D map, `W`, `A`, `S` and `D` move the map, and `R` and `F` move it up and down. The game clicks when a star you can pick comes under the centre, and the mod says its name and whether you can refuel there. `Space` then opens the card about the system. If it's the star you walked to with `Ctrl`, the mod says that too.
- **Walking from star to star:** While the Galaxy Map is open and you aren't typing, hold `Ctrl` to walk between the stars. Each press goes to the nearest star that way and says its name, how far it is from the star you left, and whether you can refuel there. The directions never turn, even when the map on screen does. Picture yourself facing the centre of the galaxy.
  - `Ctrl + Up Arrow` goes toward the centre and `Ctrl + Down Arrow` away from it. `Ctrl + Left Arrow` and `Ctrl + Right Arrow` go to the sides. `Ctrl + Page Up` and `Ctrl + Page Down` go up and down.
  - The opposite key takes you back to the star you came from, and the line then says "back". A star that is also off to another side says so, such as "also right and down".
  - `Ctrl + End` says which star you are at, and how far away and which way your ship is. `Ctrl + Home` takes you back to your ship's system.
  - `Ctrl + Enter` moves the game's map to the star you are at. It works from the menus of the map too, but not while you type. The mod presses the keys that move the map until the game has the star under the centre, and then `Space` opens the card about the system. It says how far the star is, and every 10 seconds how far is left. The game also clicks at the stars it passes, so wait for "press Space to open it". Any key you press stops it, `Space` too. It picks nothing and plots no route.
  - The walk starts at the system picked on the map, or at your ship. Picking another system in the game, for example from a bookmark, moves the walk there, and so does moving the map to a star yourself. Until you press `Ctrl + Enter`, the walk doesn't move the game's map. It knows every star around you, also those the map on screen isn't showing, but it never takes a step of more than 20 light years.
- **Walking the System Map:** The System Map draws a line from each star with everything that goes around it, and below each planet what belongs to that planet. `View system map` on the card of a system opens it, also for a system you aren't in. The mod says the name of the system and how many places the map has.
  - `Ctrl + Right Arrow` goes outward along the star's line, and `Ctrl + Left Arrow` goes back towards the star. A planet says what belongs to it, such as "AY Indi A 2, planet, 14 fleet carriers and Farkas Dock".
  - `Ctrl + Down Arrow` goes through what belongs to the planet, which is stations, installations, carriers, moons and at the end the settlements on the ground. `Ctrl + Up Arrow` goes back up.
  - `Ctrl + Page Down` and `Ctrl + Page Up` go to the next and the previous star. `Ctrl + Home` goes to the first star, and `Ctrl + End` says where you are.
  - `Ctrl + F` searches by typing, as on the Navigation tab. `Up Arrow` and `Down Arrow` go through the matches, and `Enter` goes to the one you chose.
  - `Ctrl + Enter` moves the game's pointer to the place. The mod holds the keys that move the pointer and zoom the map, and any key you press stops it. If the buttons beside a card or on the left have the focus, the mod presses `Backspace` first to get back to the map.
  - Then tap `Space` to open the card of the place, or hold `Space` to plot a route to it. In the system you are in, holding `Space` sets it as your target. The mod says "Route plotted to Farkas Dock", so you know that the station and not only the system was taken.
  - When a card opens, the mod says "Card open" and reads all of it. Any key stops it, and `Left Alt + Down Arrow` reads it line by line. `Right Arrow` goes to the buttons beside it, and `Up Arrow` and `Down Arrow` go through them. Each opens another page with `Space`, such as Planetary Information or Market Information. The keys with `Left Alt` read the page that is open. If that is not the page of the button you are on, they say so first, such as "Open page: Description". A button that can't be used says "unavailable".
  - `Left Arrow` goes to the panel on the left. It has your bookmarks, the views of the map, and below them **Factions**, **Powerplay Information** and **Points of Interest**. `Space` opens one, and the keys with `Left Alt` read it here too. `Backspace` leads back to the map. On the map itself it closes the map.
  - The map has three views, and it opens in the one you chose last. The **Map View** is the one to use. The **Orrery View** draws the same places where they are in space. The mod then says "Orrery View" when the map opens, and the walk and the search work there too, but `Ctrl + Enter` only works in the Map View. The **Architect View** is for a system that you colonise. To change the view, go to it in the panel on the left and press `Space`. You are on the map right after that.
  - The pointer can also be moved by hand with `W`, `A`, `S` and `D`. The map pulls it back to the nearest place when you let go, so hold the key until you hear the next name. "Map cursor, nothing here" means that it is between two places.
  - Ports and settlements on the ground come last under their planet, each with its name. If a planet has more than three of them, its own line only says how many. The search finds them by name too. `Ctrl + Enter` on one of them goes to its planet, zooms in with `Z` and turns the planet until the game has picked the place, which takes about 10 seconds. Then hold `Space` to plot a route to the settlement itself. For the next place anywhere else, the mod zooms out again with `X`. If you zoomed in yourself, `W`, `A`, `S` and `D` turn the planet and no longer move the pointer.
  - A fleet carrier on the star's line circles the star itself, and one under a planet circles that planet. Several at the same place are one entry with a number, as on the screen. When you step on that entry, the callsigns of all of them follow, and any key stops the list. The search finds each callsign too, and `Ctrl + Enter` goes to the group. A single carrier says its callsign.
  - Megaships, Thargoid Titans, system colonisation ships and construction sites say what they are. In a system that is being colonised, a planet also says how many free slots for new stations the map shows there.
  - "Unknown place" means that the map shows something there that the mod doesn't know. You can still go to it with `Ctrl + Enter` and open its card with `Space`. The session log notes its type.
- **Plotting a route to a mission:** Press `Left Arrow` for the left panel, move to **My Active Missions** and press `Space`. Each mission says its system and "Hold to Plot Route". Hold `Space` until you hear "Route plotted".
- Press `Escape` or `` ` `` to return to the cockpit.

## Arrival at a star

After a jump the mod cuts the throttle to zero and says "Arrived at star, throttle zero". You turn the ship yourself. With a destination or a next jump, "Beacon guiding you around the star" leads you past the star on the side of your destination. Without one, "Beacon guiding you away from the star" leads you the shortest way out. "Path clear" then names what the beacon points at, or says "no destination" before the beacon goes silent.

- **Audio polarity:** The ticks come from where you should fly, and the low rumble comes from the star. Steer towards the ticks and away from the rumble. With `Left Alt + C` off, you hear only the spoken warning with the way to steer.
- **Fuel scooping:** A fuel scoop fills the tank close to most stars. The starter Sidewinder does not have one. While you scoop and the heat is below 68%, the warnings about the star and the detours of the beacon rest, and you hear a soft sound that marks where the star is. They come back at 68%, when the heat can't be read, when the ship overheats, or when you stop scooping. The warnings about heat while the drive charges always stay on.

### Scooping fuel from a star

Stars of the classes K, G, B, F, O, A and M can be scooped. The scoop works by itself in a zone around the star, and the dashboard can lead you there.

1. In supercruise, open the dashboard with `/` and go to **Navigation and Route**. The first line is **Fuel scoop guidance**. It says "off" with the name of the star, "on", or why it is not available, such as "class T star, not scoopable" or "fuel tank full".
2. Press `Enter`. The dashboard closes and you hear "Beacon to the scooping zone, RBS 742".
3. Press `Shift+1` for a quarter of the throttle and follow the ticks. They lead past the star and never straight at it.
4. At "Good scooping speed, press X", press `X`. The beacon goes silent while the ship is in the right place, and ticks again when you have to correct.
5. Wait for "Fuel tank full, move away from the star". The beacon then leads away from the star and on to your next jump.

`Enter` on the same line stops it, and so does `Home`. It also ends at 68% heat, when you pick another target, and when the drive charges. The mod works out the zone for each star from its real size, with the rule that the game uses itself. If the ship comes too close, the game throws it out of supercruise and damages it, so turn away when you hear a warning about heat or impact.

## Supercruise by hand

Without Supercruise Assist you fly to the station yourself. The game shows how many seconds you need at your current speed, and sighted pilots keep that figure near 7.

1. Choose the station on the Navigation tab and choose **Lock destination**.
2. Set the throttle to 100% with `Shift+4` and follow the beacon.
3. Listen for "seconds at current speed", which is the distance divided by your speed right now. The ship slows all the way in, so the figure stays near 7 for up to a minute on a good approach.
4. At "Slow down", ease the throttle back. About 75%, or `Shift+3`, is a good start. Hold it once you hear "Speed is right". At "Too fast", cut the throttle to zero with `X` until your speed is right again.
5. The mod says the distance as you pass 1 light second, then 100, 10, 5 and 1 megameters, then 500 kilometers.
6. When you hear "Press Left Ctrl+J to disengage", press `Ctrl+J`. You drop into normal space near the station. This comes within 1 megameter and below 1 megameter per second.

The distances and the speed prompts are silent while Supercruise Assist flies the ship.

## A planet or star in the way

The compass points straight at your destination, even through a planet, a moon or a star. If you fly into its surroundings, the game throws you out of supercruise with "Emergency stop - too close!". The beacon and the spoken lines below help you past it. They need the beacon switched on (`Left Alt + C`).

1. **"Sharur A 3 is in the way, beacon guiding you away first"** means that the planet or star is too close for a turn. The beacon points straight away from it. Keep the beacon ahead and fly at full throttle, because flying slowly keeps you beside it, and near a star the ship heats up.
2. **"Sharur A 3 is in the way, beacon guiding you around it"** means that there is room. The beacon leads you past the edge.
3. **"Aldrich Station is on the far side of the planet, beacon guiding you around"** means the same for a station near the planet that hides it.
4. **"Path clear, beacon on Battuta Station"** with a chime means that the way is free. The station can be far behind you after flying away from a planet.

The mod checks every star, planet and moon on your scanner and uses its real size. Planets and moons beside your way do not move the beacon.

The rings of a planet count too, because flying into one throws you out of supercruise as well. You then hear **"Dromi 1 A Ring is in the way, beacon guiding you around it"**. If your destination is inside a ring, such as a resource extraction site, a signal or an asteroid base, the beacon leads you to it from above or below at a slant. You hear that line only if your way there is too flat or goes through the ring. When you enter supercruise inside a ring, you can leave it in any direction.

While your FSD charges beside a planet or star, the game may show an escape vector, which is a direction away from it. You then hear **"Beacon on escape vector"**. When you enter supercruise, the beacon can be silent for up to 4 seconds until the mod knows what is near the ship. On game versions other than 4.5.0.2 the mod estimates the planet's size from the scanner, and its warnings can come late.

## Around a planet

Two lines around a planet matter, and each planet has its own heights. On Dromi 3 a, orbital cruise begins at about 700 kilometers and the drop line is at about 25. Orbital cruise is a slower kind of supercruise. Below the drop line the ship glides if the nose is at a good angle, and otherwise drops to normal flight. The mod says "Entering orbital cruise", "Leaving orbital cruise" and "Passed the drop line" with the height of the line, and "Close to the drop line" when you sink towards it with the nose too flat or too steep for a glide.

1. Lock the surface settlement from Navigation and approach in Supercruise.
2. Follow the beacon (`Left Alt + C` if you switched it off). The mod says whether the port is on this side or on the far side of the planet. The beacon leads you around the planet if it must, and then to a point from which the descent has a good angle. At **"Descend now, beacon on Aitkins Hub"** it points down to the port. If you hear **"Ship inverted"**, roll the way it says until the tone stops, because upside down the beacon's "up" leads towards the ground. During Glide keep the nose between 7 and 57 degrees below the horizon. `Left Alt + P` reads your altitude and angles.
3. At **"Glide complete"** the mod says how far the port is and where your nose points. Bring the nose up to about level, approach within 7.5 km if you are farther away, request docking in `1` Contacts, and let the Docking Computer land you on the surface pad.

## Landing on open ground

You can land away from ports on any planet or moon that is marked as landable in Navigation.

1. After the glide, fly down to about 200 meters, level the ship and stop with `X`.
2. Lower the landing gear with `Ctrl + L`. The game checks the ground only with the gear down and close to the ground. On the first landing this began at about 100 meters.
3. Press `Left Alt + N` to find flat ground, and follow the beacon to it.
4. When you hear "Over flat ground, sink with F", sink slowly with `F`. Three rising notes mean that the ground below is flat enough. They repeat every three seconds while it is, so silence means that the ground is not good or not checked. Two softer notes only mean that the ship is level again.
5. On gentle ground the ship tilts into place by itself when it touches down. Wait for "Landing Successful", which took 20 seconds on one landing.

`Left Alt + L` says what the ground is like, its slope, how the ship lies, the altitude and how fast you sink, such as "Suitable terrain, slope 9 degrees, not aligned, altitude 60 meters, sinking 3 meters per second". Above 10 degrees it adds "probably too steep", and the rising notes stay quiet there. The game calls slopes of up to 20 degrees suitable, but it refused the ship on a slope of 14. Higher up you hear "Ground not checked yet". "Slow Down" is the game's own warning, and `R` slows the ship.

To take off, hold `R` and then raise the gear.

### Finding flat ground

`Left Alt + N` looks for the nearest place that is flat enough for your ship and has no rock on it, up to a kilometer away. It works below 500 meters on game version 4.5.0.2. You hear something like "Flat ground, 110 meters, behind, left, 23 meters lower, slope 4 degrees", and the beacon moves there. Press the key again within ten seconds for the next place. Later presses search again from where the ship is.

- The beacon stays at the height of the ship, so you can fly level. It points higher when the ground on the way comes close.
- Within 25 meters the beacon goes quiet and the mod says how far to slide, such as "8 meters left, 3 forward". `A` and `D` slide the ship to the sides. To go forward or back, tap `W` or `S` and then press `X`.
- Within 3 meters you hear "Over flat ground, sink with F". With the gear still up it is "Over flat ground, landing gear up". While you sink, the mod stays silent until the ship is 5 meters away from the place.
- "Unsuitable here, Left Alt N for the next place" comes when the ship has stood still on the ground or just above it for five seconds and the game does not accept it. That place is not offered again.
- "Too high, beacon for the flat ground paused" means that the ship is above 500 meters, where the game does not follow it over the ground. The beacon comes back when you sink.
- `End` or `Left Alt + D` says where the place is. `Home` stops the guidance. It also stops when you raise the gear, land, or select or track something else.

- The game knows rocks only up to about 150 meters away. When one turns up at the place on your way, you hear "Rocks there" and the next place, and the beacon moves to it.

Rocks that stick out less than one and a half meters are not counted. The ship has landed over small ones, but the game may still find such a place unsuitable. If it says "Unsuitable Terrain" all the way down, press `Left Alt + N` for the next place.

## Driving an SRV

The mod leads you across the ground in an SRV with a beacon that you steer by, and it warns you of edges. This works on game version 4.5.0.2.

The beacon leads to whatever you picked last. That is an object from the [object list](#object-list), a target you selected in the game, or a settlement from the navigation panel. In the training it can also follow the game's waypoint. The object list has the same keys as in the ship. Near a settlement it also has terminals, turrets, generators, hatches, containers and buildings, in a category called **Settlement**. Your own ship is called "Your ship". After a restart of the mod in the SRV it is an ordinary ship in the list until you have been back on board.

### Steering by the beacon

- **A short, rough buzz:** the goal is behind you. Turn towards the side it comes from.
- **A hollow tick:** the goal is to that side. The ticks get faster as you turn towards it.
- **A soft choir:** you are heading for it. The choir moves to a side when the SRV drifts, and it is softer while you stand.

The note of the ticks and the choir tells you about the ground in front of the nose. A high note is a climb, a low note is a descent, and the middle note is level ground. The note keeps its height while the SRV is in the air. If you hear "Ground not known", the mod has no data about the ground ahead, and the middle note then means nothing until you hear "Ground known".

Within 20 meters of an object or a target you hear "Reached" and its name, and the beacon goes quiet. It comes back when you are more than 40 meters away or pick something else. With the beacon switched off there is no "Reached" and no route.

### Edges

"Edge, 60 meters, clear to the left" means that the ground drops away 60 meters ahead, and that a turn to the left leads around it. If no side is clear, the line ends after the distance. In reverse the mod checks the ground behind you. The line repeats while you keep rolling towards the edge.

### Walls and rocks

"Wall, 100 meters" means that a building or the side of a platform is straight ahead. It comes at 150, 100, 50 and 20 meters, and from 50 meters on it adds the side that is free, such as "clear to the left". A rock comes only when you would be there within four seconds, or within 20 meters, because among rocks there is nearly always one ahead. "Obstacle" is something else, such as crates, a lamp or a parked ship. In reverse the mod checks the way behind you. On a route these lines come only when the wall is near, because the route leads around it.

Hills are not said. The note of the beacon rises for them. The mod knows rocks up to about 150 meters away, and it says nothing about those that the SRV rolls over.

### A route around walls and steep ground

`Left Alt + R` plans a way that keeps off buildings, rocks, edges and steep climbs, and the beacon then leads along it. Press the key again to go back to the straight line.

- "Route, 1,480 meters" is the length of the way.
- "Route, 600 meters, then not known" means that the ground is only known that far. The mod plans the rest on the way.
- "No route found" means that the beacon stays on the straight line.
- "No route, the distance is not known" comes for the waypoint of the training, which has no distance.

Rocks are only known up to about 150 meters away. When one turns up on the way, the mod plans again without a word. A building counts as a closed box, so the route does not use gates or gaps. It does use the ramps up to a platform, such as those of the settlement in the training. If the SRV stands with its nose at a wall, back off first, because it needs room to turn. To have a route planned for every goal without the key, tick **In the SRV, Always Lead Around Steep Ground** on the **Mod** tab of the launcher. It is off at first.

### A place with a clear shot

`Left Alt + N` in the SRV finds a place from which nothing is between your gun and the target, such as a generator behind a wall. The target is what the beacon is on, so select it with `T` or track it in the object list first.

1. Press `Left Alt + N`. You hear "Route to a clear shot, 150 meters", and the beacon leads around the walls to that place.
2. Follow the beacon until you hear "Clear shot", and stop there. The beacon is on the target again.
3. Turn until you hear the choir, select the target with `T` and shoot.

The game selects a generator with `T` only from about 48 meters or nearer, so the way to one ends there. If `T` gives you something else, creep on towards it and press `T` again. A generator can have a shield around it that is open on one side, and the way then leads to that side.

"Clear shot" right after the key means that you can shoot from where you are. "No clear shot found" means that the mod knows no such place. Press the key again on the way to switch the route off. The mod works this out from the boxes around the buildings and from the ground, so a small thing in the way can be missed.

### The lock tone

When the gun of the SRV is on the target you have selected, you hear the lock tone that the ship has in combat. While you drive, the gun follows a selected target by itself, as far as it can turn. The tone means that you can shoot. "Wall in the way" means that the gun is on the target but something stands in between, and then there is no tone. `Left Alt + N` finds a better place.

### Aiming the turret

In turret mode, which `Ctrl + U` switches on and off, the beacon belongs to the turret. It sounds as in flight, with ticks for higher and lower and to the sides. `I` and `K` raise and lower the turret, `J` and `L` turn it. The chime means that the turret points at the target, and the lock tone takes over when you can shoot it. A terminal that is to be scanned has only the chime. The larger and nearer the target, the easier the chime comes.

Select the target with `T` or track it in the object list before you switch to the turret, because the scanner gives nothing in turret mode. The beacon remembers where the target was, so this works for things that stand still. Without a target it stays with the SRV.

### Lines and keys while driving

The mod says these lines by itself.

- "Throttle 30%" when you let go of `W` or `S`.
- "Hull 52 percent" after the hull has dropped.
- "Not moving" when a speed is set and the SRV has stood still for two seconds.
- "On its side" when the SRV has tipped over, and "Upright" when it stands on its wheels again.
- "Beacon on target, Defence Turret" when you select a target.
- "Board Ship" when you are close enough to your ship to drive back into it.
- The messages on the display in the game's own words, such as "Use [SPACE] to fire SRV turret".

Distance and direction are only spoken when you press a key.

- `Left Alt + D`: What the beacon is on and how far away it is.
- `Left Alt + G`: Which way to turn.
- `Left Alt + H`: Hull, shields and fuel.
- `Left Alt + S`: Speed and throttle.
- `Left Alt + C`: The beacon on or off.
- `Left Alt + Q`: The beacon on your target or on your destination.

## Docking

Request docking within 7.5 km, on the Contacts tab of the External Panel. With an Advanced Docking Computer, set the throttle to zero with `X`, and the ship lands by itself.

To land by hand, use `Left Alt + L` once docking is granted. It says how the ship lies above the landing pad. This works inside stations, on outposts and at planet ports. The mod does not guide you through the entrance of a closed station yet, so keep a docking computer for those.

## Obstacles

In normal space the beacon stays on your target or destination and does not lead around obstacles. A hum comes from the side where the obstacle is. The spoken warning says how far away it is and which way to turn, such as "Obstacle ahead, 390 meters, evade up". It warns once more when the game says the obstacle is close. "Reverse throttle" means that a flat surface is close in front of you.

If your speed drops to zero although the throttle is up, you are touching something. Press `X`, reverse for a moment, turn away, and then fly forward again.

## Interdictions

When another ship tries to pull you out of supercruise, the mod says "Interdiction detected" and what you can do.

- **Fight it:** Follow the beacon, which leads to the escape vector. If you stay on it long enough, you hear "Interdiction evaded".
- **Give in:** Press `X`. You drop into normal space, but the drive cools down much sooner. Put power into systems and engines, boost away, and press `Ctrl+J` when you hear "FSD cooldown complete, press Ctrl+J now to escape".

## Fire groups

A fire group decides what your two triggers do. `Space` is primary fire and `B` is secondary fire. You can have up to eight groups, and `N` and `Shift+N` switch between them while you fly.

Open the Internal Panel with `4` and press `E` until you hear "Fire Groups". The tab is a grid. Each row is one weapon or scanner, and each column is one group.

1. `Up Arrow` and `Down Arrow` move between weapons and scanners. `Left Arrow` and `Right Arrow` move between groups.
2. Each cell says the name, the size and rating, the group, and the trigger, such as "First Pulse Laser, 1G, group A, primary fire". "Empty" means the weapon does nothing in that group. "First" and "Second" are added when you have several of the same weapon, in the order of the list.
3. `Space` changes the cell from empty to primary fire, then to secondary fire, then back to empty. You hear only the new value.
4. The last column says "new group". Putting something in it creates that group.
5. `Left Alt + Down Arrow` and `Left Alt + Up Arrow` read a summary one line at a time. It says what is on each trigger in each group, and then what is not assigned to any group.

### Prospecting asteroids

A prospector limpet needs a trigger in a fire group, and limpets in the cargo hold. When it reaches an asteroid, you hear what is in it, with the largest share first, such as "Asteroid: Platinum 28.9%, Gold 12.2%. Material Content: High". If the asteroid has a core or has been mined before, you also hear "Core Detected: Alexandrite" or "62% remaining". For an empty one you hear "Asteroid is depleted". With speech set to quiet, the mod does not say this.

### Refinery

The refinery is on the Inventory tab of the Internal Panel. It has two parts, and every item says which one it is in. "Bin 1, Bertrandite, 16%" is a bin of the refinery. "Hopper, Coltan, 20%" is a mineral in the hopper, where fragments wait. "Hopper, Vent" is the game's button beside those minerals.

## Weapon range and the lock tone

In combat, a steady tone tells you that your gun is locked on and that its shots reach the ship. The tone gets louder as your hits get stronger.

Every gun has two distances. Up to the shorter one it does full damage. From there the damage falls evenly, and at the maximum range it is zero. The mod reads both from the guns in your active fire group.

- **Only ticks:** no gun in the group reaches the ship, or no gun is locked on yet. Fly closer and follow the ticks.
- **Quiet tone:** a gun reaches the ship, but its hits are weak. Keep closing in.
- **Tone at full volume:** a gun does full damage from here.

A short tick means that one of your own shots has just hit your target. Lasers, cannons and turrets all count. When you hit it all the time, the ticks come quickly one after the other, up to five in a second, so there is not one for every shell. Hits by other ships make no tick.

The tone is only for guns you have to aim, which are fixed and gimballed ones. A turreted gun turns to the target by itself, so it starts no tone and does not change the volume. It can still hit while you hear only ticks. A fire group with nothing but turrets has no tone.

If the fire group has several guns to aim, you hear one tone for all of them. Its volume follows the gun that does the largest share of its full damage at that distance. This is what you hear with a Pulse Laser and a Multi-Cannon in one group:

| Distance | Multi-Cannon damage | Pulse Laser damage | Sound |
| --- | --- | --- | --- |
| Beyond 4 km | none | none | only ticks |
| 3.5 km | 25% | none | quiet tone |
| 3 km | 50% | none | louder tone |
| 2 km | 100% | 40% | full volume |
| 1 km | 100% | 80% | full volume |
| 500 m | 100% | 100% | full volume |

Full volume means that at least one gun does full damage, not that all of them do. The tone does not say which gun it is. In this group, fire the Multi-Cannon when the tone is loud, and add the laser from about 1 km. To hear the volume for the laser alone, make a fire group that has only the laser in it.

The distances are about damage and not about aim. Shells from cannons and Multi-Cannons need time to arrive, so a ship that turns can dodge them even at full volume. Closer is safer.

### Turrets

With a ship targeted, a turreted gun fires by itself after you have pressed its trigger once. Without a target the press did not switch the turrets on in the one test so far, and the mod says nothing then. A second press does not stop it. It stops when you put the hardpoints away, and players report that changing the fire group stops it too. The mod says "Pulse Laser turrets activated" and "Pulse Laser turrets deactivated", with the name of the guns that changed. A press before all of them are out switches on only those that are ready. Then you hear, for example, "1 of 3 Pulse Laser turrets activated", and another press a moment later brings the rest.

Turrets are switched off each time you deploy the hardpoints. In the fights recorded so far, the game also switched them off when the target was destroyed or lost. You then hear "deactivated" without having pressed anything, and you have to press the trigger again for the next target.

## Combat

Combat is playable, but nobody has yet reported finishing a combat mission with the mod.

### Before the fight

- `Left Alt + E` reads how many hostile ships there are, and where the nearest one is.
- `Left Alt + B` reads everything on the scanner in short, and `Left Alt + H` your shields, hull and heat.
- Target a ship with `T` when it is ahead, or with `H` for the one that threatens you most. `Left Alt + T` reads it.
- `Ctrl+U` puts the weapons out. Heat, oxygen and interdiction warnings come by themselves.

### Aiming

1. The beacon leads to the targeted ship with the same ticks as in navigation (see [Beacon sounds](#beacon-sounds)). A chime and then silence mean that you are lined up but no gun has locked on yet, so fly closer.
2. A steady tone means that a gun is locked on and reaches the ship, so you can fire. It comes from the side the ship is on. Turn towards it to keep the ship in front. The above and below ticks play softly under it until the height is right.
3. For a gimballed gun, the tone is the signal that sighted pilots get when the gun's sight moves onto the target. The gun turns by itself, so the ship does not have to be straight ahead. For a fixed gun, the mod works out the lock from where the nose points.
4. When the tone stops, follow the ticks again. A lower note joins the tone when you are on the ship's tail.

The beacon does not say angles such as "left 71 degrees" while a ship is targeted. Press `Left Alt + G` when you want them.

### Distance and speed

- With weapons out, you hear "2 kilometers", "1 kilometer" and "500 meters" as you close in.
- "Coming at you" means that the ship ahead flies towards you, so the pass will be short. "On its tail" means that you are behind it and can keep firing.
- "Blue zone" means that your speed is in the blue part of the speed gauge, where the ship turns best. "Below blue zone" and "Above blue zone" mean that you are slower or faster than that. The game sets where the zone starts and ends, and it gets wider with more power in the engines.
- "70 slower than target" means that the target flies 70 meters per second faster than you. "20 faster than target" means that you are the faster one. "Matched speed with target" means that the two are within 10. You hear this when a ship has been your target for two seconds, when the comparison changes, and each time your own speed has settled after a change. To stay behind a ship that flies away from you, move the throttle until you hear "Matched speed with target".
- Every time your shots take another 10% off the target's hull, the mod says how much is left.

## Full Spectrum Scanner

The Full Spectrum Scanner (FSS) finds the planets, belts, and signal sources of a system from where you are. The keys below are those of the `EliteAccessKeyboard` preset. Tuning and aiming guidance needs game build 4.5.0.2.

1. In supercruise, set the throttle to zero (`X`) and switch the HUD to Analysis mode (`Shift+M`). Open the scanner with `'` (apostrophe).
2. If this system has not been scanned yet, the mod reads the game's prompt for the discovery scan. Hold `Space` until you hear "Discovery scan complete" with the number of bodies.
3. The mod says what is left, for example "Left to find: 1 icy body, 12 asteroid clusters".
4. Tune with `D` (up) and `A` (down). Short tones rise and fall with the tuner, and the mod says the type you are on and how many are left in the whole system. Gas giants take up a wide part of the tuner. Stop anywhere in it, and the mod leads you to the nearest one and says at "Centred" whether to tune higher or lower.
5. The mod leads you to the nearest signal of that type, for example "Signal 1, icy body, 14 left, 23 up". Turn with `J` (left), `L` (right), `I` (down), and `K` (up). The beacon ticks come from the signal's direction. The mod says the direction again when you stop turning, in tenths of a degree when you are close.
6. At "Centred", you also hear "matches", or whether to tune higher or lower. When it matches, press `E` to zoom in.
7. One zoom is often not enough. After "Zoomed in", the angles are larger, so center the signal again and press `E` again until the mod names what you found. If you hear "Adaptive zoom failed", center it more closely and try again. "Energy tuning failed" means that the tuner is off. `Q` zooms out. "Outside the view, zoom out" means that the next signal is too far away to reach at this zoom.
8. Go on with the next signal. If you hear "5 more bodies not in the scanner's list yet", the game counts more bodies than the mod can find in its list. In the wide view, "3 more here" means that other signals lie on top of this one. "Behind the star" means that the star next to your ship covers the signal. The game then says "Adaptive zoom blocked", so take the other signals first. To reach this one, close the scanner, fly away from the star and open the scanner again.
9. Close the scanner with `Backspace`.
