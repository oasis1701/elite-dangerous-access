# Keys and features of the mod

This page describes every key and feature of the mod in full. If you are new to the game, start with the [tutorial](../tutorial.md), which teaches the same things one flight at a time.

## Contents

1. [Preset keys](#preset-keys)
2. [Cockpit panels](#cockpit-panels)
3. [Ship dashboard](#ship-dashboard)
4. [Left Alt keys](#left-alt-keys)
5. [Global keys](#global-keys)
6. [Beacon sounds](#beacon-sounds)
7. [Prompts of the ship](#prompts-of-the-ship)
8. [Object list](#object-list)
9. [Navigation details line by line](#navigation-details-line-by-line)
10. [Reading a mission](#reading-a-mission)
11. [Buying and selling goods](#buying-and-selling-goods)
12. [Galaxy map and system map](#galaxy-map-and-system-map)
13. [Arrival at a star](#arrival-at-a-star)
14. [Supercruise by hand](#supercruise-by-hand)
15. [A planet or star in the way](#a-planet-or-star-in-the-way)
16. [Around a planet](#around-a-planet)
17. [Docking](#docking)
18. [Obstacles](#obstacles)
19. [Interdictions](#interdictions)
20. [Fire groups](#fire-groups)
21. [Weapon range and the lock tone](#weapon-range-and-the-lock-tone)
22. [Combat](#combat)
23. [Full Spectrum Scanner](#full-spectrum-scanner)

## Preset keys

These are the keys of the `EliteAccessKeyboard` preset, which you apply on the **Mod** tab of the mod's launcher. It backs up your keys and does not touch the game's installation. It keeps what you have set on a stick, throttle or gamepad, including reversed directions, dead zones and the throttle range. The game stores two inputs for each action, so the preset's key takes the first place and your button the second. If you had two buttons on the same action, the launcher names the action whose second button was replaced. Each time you apply the preset, a copy of the old file is saved in the game's `Bindings` folder, with a name ending in `.bak`. To add a stick, see [Use a flight stick](../tutorial.md#use-a-flight-stick) in the tutorial.

- **Right-Hand 3-Axis Rotation (no mouse drift):** `K` Pitch Up, `I` Pitch Down (as on a flight stick, the lower key pulls the nose up), `J` Yaw Left, `L` Yaw Right, `U` Roll Left, `O` Roll Right.
- **Left-Hand 3-Axis Thrust & Throttle:** `W`/`S` throttle up/down, `A`/`D` lateral thrust left/right, `R`/`F` vertical thrust up/down, `X` 0% Stop, `Tab` Engine Boost; throttle presets on `Shift+1` (25%), `Shift+2` (50%), `Shift+3` (75% Supercruise 7-second deceleration), `Shift+4` (100%).
- **Weapons, Targeting & Defense:** `Space` Primary Fire / Scan, `B` Secondary Fire, `T` Target Ahead, `H` Highest Threat, `,` / `.` Cycle Hostiles, `G` / `Shift+G` Cycle Ships, `Y` / `Shift+Y` Subsystems, `N` / `Shift+N` Fire Groups; defense keys on `Shift+X` Heat Sink, `Shift+C` Chaff, `Shift+V` Shield Cell, `Shift+B` ECM, `Ctrl+B` Scan Neutraliser.
- **Navigation & Ship Toggles (right-hand toggles on `Left Ctrl` to avoid combat `Shift` conflicts):** `Ctrl+J` Frame Shift Drive (Jump / Supercruise), `Ctrl+H` Supercruise only (and SRV Recall/Dismiss Ship), `Ctrl+K` Target Next System in Route, `Ctrl+L` Landing Gear, `Ctrl+U` Hardpoints (and SRV Turret), `Ctrl+O` new Codex discovery (only while its message is on the screen); left-hand toggles `Shift+;` Cargo Scoop, `Shift+M` Combat/Analysis HUD Mode, `Shift+Z` Flight/Drive Assist, `Shift+Delete` Silent Running; maps on `` ` `` (grave) Galaxy Map and `\` System Map; `Z` Previous Page.
- **Safety, SRV & NVDA Protection:** Unbinds **Jettison All Cargo**, bare `Left Shift`, and visual-only lights/night-vision keys that conflict with NVDA (`Insert` and Numpad), disables mouse drift, aligns SRV driving to `W`/`S`/`A`/`D` with `K`/`I` air pitch up/down, `F` vertical thrusters, `R` reverse, `N` / `Shift+N` fire groups, `Shift+M` Combat/Analysis HUD Mode, and `I`/`K`/`J`/`L` turret aim, sets FSS keys (`Space` scan, `E`/`Q` zoom, camera down `I`, up `K`, left `J`, right `L`) and DSS keys (`Space` fires a probe, `I`/`K`/`J`/`L` aim, `V` switches between the front and back of the planet), and moves fighter orders onto `Ctrl+5` through `Ctrl+-`.

## Cockpit panels

- `1`: **External Panel** (Navigation, Transactions/Missions, Contacts).
- `2`: **Comms Panel** (Chat, Inbox, Social).
- `3`: **Role Panel** (Helm, SRV, Fighters).
- `4`: **Internal Panel** (Home, Modules, Fire Groups, Ship, Inventory/Cargo, Status).
- Inside panels: `Q`/`E` switch top tabs, Arrow keys move focus, `Space`/`Enter` selects, `Backspace`/`Escape` goes back.

## Ship dashboard

- Press `/` (or Numpad `/`) to open the dashboard; press `Escape` or `/` to close.
- Use Left/Right arrows for categories, Up/Down arrows for items, and `Enter`/`Space` to hear details or trigger a ship control (landing gear, cargo scoop, hardpoints, FSD, power pips, lights, panel shortcuts, and more).
- Single-letter quick-read keys inside the dashboard: `F` Fuel, `S` Shields, `H` Hull & Heat, `P` Power Pips, `G` Ship Systems, `T` Target, `N` Navigation & FSD, `L` Location & Docking, `C` Cargo, `M` Missions, `W` Warnings, `R` Recent Comms, `A` Coordinates, `I` or `K` Help.

## Left Alt keys

Always use **Left Alt** so Right Alt (language/IME key) is never affected:

1. `Left Alt + S`: Speed, throttle gauge, and proximity warning (`PROX`).
2. `Left Alt + D`: Where you are heading. For a place in this system, its distance and, in Supercruise, the seconds at current speed and "Supercruise Assist active" while it flies for you, or "Supercruise Assist waiting" while it is switched on but does not fly. The mod adds the reason the screen gives. "Align with target destination" means that you have to point the ship more exactly, and the beacon helps with that. "Move to obtain line of sight to target" means that something, such as a planet, is between you and the destination, so fly to one side first. For another star system, "Next jump" with its name and distance. An object you have only selected nearby is read by `Left Alt + T`.
3. `Left Alt + H`: Shields, hull, and heat.
4. `Left Alt + V`: One-line flight summary.
5. `Left Alt + C`: Toggle 3D compass / cargo-scoop audio beacon. It is on from your first launch in each session. It leads to your target if you have one, such as a ship, a station or a signal, and otherwise to your destination. When the target is cleared or destroyed, it goes back to the destination. While your FSD charges it leads to the destination, and you get the spoken directions and the help with lining up even if a hostile ship is still targeted. The station you landed at is often still your target after you undock, so the beacon points back at it until you clear the target or your FSD charges. In Supercruise only a targeted ship takes the beacon. When the beacon starts pointing at something else, you hear one short line, such as "Beacon on target", "Beacon on next jump, Wolfsegen" or "Beacon on Archias Port". After a detour the line is part of "Path clear". The beacon never picks a ship itself. It is silent while you have picked nothing and have no destination, and while the docking computer launches or docks the ship. After a take-off from a planet your destination can lie below the ground, so climb first and follow the beacon once you are in supercruise.
6. `Left Alt + G`: Which way to turn, and how far, to face what the beacon leads to. `Left Alt + T` reads your target, and `Left Alt + D` says what the destination is.
7. `Left Alt + R`: The plotted route between stars and whether you can jump. It reads the current system, fuel %, the end of the route with the number of jumps, the next jump (including whether the star is scoopable), and any FSD blockers (landing gear, cargo scoop, hardpoints, mass-lock, cooldown). It does not name your destination, because `Left Alt + D` does. The two can differ, because the game keeps a route when you pick a destination in the current system.
8. `Left Alt + M`: Recent ship computer messages and damaged or offline module alerts.
9. `Left Alt + O`: Active objectives and mission prompts.
10. `Left Alt + P`: How the ship is near a planet: altitude, nose, tilt of the wings, landing guide, heading, and gravity. The nose is given in degrees above or below the horizon, which means the same whether the ship is upright or upside down. Above orbital cruise the game hides both, so the mod works them out from where the scanner shows the planet. With the nose steeper than 70 degrees you hear "tilt not clear", and "nose and tilt not shown yet" when the scanner gives nothing. Nose, tilt, and heading are not spoken by themselves. Only being upside down is.
11. `Left Alt + A`: Toggle the horizon sounds near a planet: a tone while the ship is upside down, and a chime when it is level again.
12. `Left Alt + L`: Manual landing-pad alignment status (inside stations and on exterior pads once docking is granted).
13. `Left Alt + T`: Target (name, distance, and shields, hull and subsystem for a ship) and weapon/hardpoint/fire-group status.
14. `Left Alt + B`: Nearby stars/bodies and 3D radar contacts summary (hostiles, armed ships, locked target, nearest contact).
15. `Left Alt + F`: Nearest star neutral 3D bearing (matching `Left Alt + G` degrees) with hazard-zone status, heat, fuel, scoopable star class, and active scoop rate.
16. `Left Alt + E`: Hostile ship count and nearest hostile neutral 3D bearing, distance (`m`/`km` in normal space), closing/opening cue, and lock status (or armed ships separately when no hostiles are present).
17. `Left Alt + Q`: Moves the beacon between your target and your destination. You hear "Beacon on destination, Mawson Dock" or "Beacon on target, Dimery Prospect". It changes neither of them. This helps after a launch, because the game keeps the station you have just left targeted until you enter supercruise. An object you track with `Home` counts as a target here. When you target or track something new, the beacon goes to that.

## Global keys

- `Ctrl + Alt + F9`: Accessibility help.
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

The object list has everything a sighted pilot can notice around the ship. That is what the scanner shows, such as ships, stations, wakes, canisters, mining fragments and limpets, and the rocks of a ring, which the scanner never shows. Most things have the name that the game gives them, such as "High Energy FSD Wake" or "Canister (Gold)", and stations are called by their own name. Once you have scanned a ship to the end, you also hear its pilot, as in "Viper Mk IV, Joe O'Byrne, 1.4 km, ahead". In supercruise the list has the ships on the scanner and the stars, planets and moons that the scanner marks, as in "Sharur A 4, planet, 634 light seconds, ahead". Distances are in light seconds, or in megameters when something is close. In a system without population, a planet or moon that you have not scanned is listed without its name. It works on game version 4.5.0.2, while no panel is open.

1. `Page Down` and `Page Up`: Next and previous object, nearest first. You hear what it is, how far away it is and roughly where, such as "Large rock, 800 m, ahead, right and above, 2 of 14". A rock that your ship has mined out is called "Depleted large rock". So is one that was already empty when you hit it, once the game has told you.
2. `Ctrl + Page Down` and `Ctrl + Page Up`: Next and previous category. Empty ones are skipped.
3. `Shift + Page Down` and `Shift + Page Up`: Shorter and longer range. The steps are 1, 3 and 10 km and everything, and in supercruise 10, 100 and 1,000 light seconds and everything.
4. `Home`: Track the object with the beacon. Press it again on the same object to stop.
5. `End`: How far away the tracked object is, and roughly where.

The beacon is always on the last thing you picked. Targeting something in the game ends the tracking, and so do charging the Frame Shift Drive, docking, and going into or out of supercruise. During an interdiction the beacon leads to the escape vector. When the tracked object is gone, you hear that it is lost and what the beacon is on now. When the scanner can't be read for a few seconds, the beacon goes quiet and you hear "No scanner reading". It comes back by itself. Tracking does not target anything in the game.

The order stays the same while you step through the list, and is sorted again after 10 seconds without a key. The distance to a rock is an estimate of the distance to its surface. Rocks more than 10 km away are left out. In the cockpit these keys no longer change the range of the scanner display.

## Navigation details line by line

Opening an entry in the Navigation list reads its facts and description in full. To hear them again one at a time:

1. `Left Alt + Down Arrow`: Next line. A line is one fact, such as "Has Rings: Yes", or one sentence.
2. `Left Alt + Up Arrow`: Previous line.

At the last or first line, the same line is read again. Focus stays on the pop-up's button, so `Space` still activates it. These two keys also read the open mission on the Mission Board, the goods in the Commodities Market and the summary on the Fire Groups tab, all described below. Everywhere else the game receives them.

## Reading a mission

In the list of the Mission Board, each mission says its name, destination, and reward. Press `Space` to open one.

On the mission's page, `Left Alt + Down Arrow` and `Left Alt + Up Arrow` read the whole mission one line at a time. You hear the tasks, the threat level, the time left, the place, the cargo, and the reward. This works from every button on the page, including **Accept Mission**. Missions without a reward, such as "Conflict Training Area", have no details panel to move to, so these keys are the only way to read them.

## Buying and selling goods

The Commodities Market has a **Buy** tab with the goods this station sells, and a **Sell** tab with the goods it takes. The mod says the category when it changes, and then the item.

- On the **Buy** tab you hear "Scrap, buy for 111 credits, supply 9,572, profit 160". Supply is how many units the station has. Profit is what you would make on one unit at the galactic average price. The **Profit** button lets you compare with one station instead, and "no price to compare" then means that this station does not trade the item.
- On the **Sell** tab you hear "Coffee, sell for 1,743 credits, demand 205, profit 320, mission needs 2". Demand is how many units the station wants. "No real demand, sold here" means that the station sells the item itself and pays little for it. Goods on this tab are not for sale here. "Mission goods sell with care" means that you carry goods a mission needs, so do not sell them.

`Left Alt + Down Arrow` and `Left Alt + Up Arrow` read the details of the item one line at a time. Stations that sell it come first, such as "Produced By Matet, 12.58 light years, Coelho Station, costs 1,297 credits". Stations that buy it follow. This is how you find out where to buy goods for a mission.

Press `Space` on an item to open the window for buying or selling it.

1. The focus starts on the amount. `Right Arrow` and `Left Arrow` change it, and you hear the amount and the total, such as "1 of 2, 1,744 credits". When you sell, it also says what you make compared with the price you paid, such as "862 credits Profit".
2. `Down Arrow` moves to **Buy** or **Sell**, and `Space` confirms.
3. The right side of the window lists stations. "Stations that buy it" says what each one pays, and "Stations that sell it" says what each one charges. `Space` on a station shows it on the galaxy map. You don't need this side to buy or sell.

## Galaxy map and system map

- Press `` ` `` for the **Galaxy Map** or `\` for the **System Map**.
- **Searching and Plotting Routes:**
  1. Move to the **Search** icon on the left bar and activate the search box. While the Galaxy Map (or Comms / any text input field) is open, the `/` dashboard pauses automatically so your keystrokes go straight into search.
  2. Type a system name (such as `Sharur` or `Matet`), press `Enter`, then move down to the search result and choose **Plot Route** on the right-hand bar.
- **Browsing Map Modes & Filters:**
  - Open **Map Mode** on the left bar to filter by **Pilots' Federation**, **Allegiance**, **Economy**, **Star Type**, **User Data**, and more. Each button announces its label and current filter setting.
  - Moving across stars in the map announces nearby system info cards.
- **Plotting a route to a mission:** Press `Left Arrow` for the left panel, move to **My Active Missions** and press `Space`. Each mission says its system and "Hold to Plot Route". Hold `Space` until you hear "Route plotted".
- Press `Escape` or `` ` `` to return to the cockpit.

## Arrival at a star

After a jump the mod cuts the throttle to zero and says "Arrived at star, throttle zero". You turn the ship yourself. With a destination or a next jump, "Beacon guiding you around the star" leads you past the star on the side of your destination. Without one, "Beacon guiding you away from the star" leads you the shortest way out. "Path clear" then names what the beacon points at, or says "no destination" before the beacon goes silent.

- **Audio polarity:** The ticks come from where you should fly, and the low rumble comes from the star. Steer towards the ticks and away from the rumble. With `Left Alt + C` off, you hear only the spoken warning with the way to steer.
- **Fuel scooping:** A fuel scoop fills the tank close to most stars. The starter Sidewinder does not have one. While you scoop and the heat is below 68%, the warnings about the star and the detours of the beacon rest, and you hear a soft sound that marks where the star is. They come back at 68%, when the heat can't be read, when the ship overheats, or when you stop scooping. The warnings about heat while the drive charges always stay on.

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

The compass points straight at your destination, even through a planet or a star. If you fly into its surroundings, the game throws you out of supercruise with "Emergency stop - too close!". The beacon and two spoken lines help you past it. They need the beacon switched on (`Left Alt + C`).

1. **"Sharur A 3 is in the way, beacon guiding you away first"** means that the planet or star is too close for a turn. The beacon points straight away from it. Keep the beacon ahead and fly at full throttle, because flying slowly keeps you beside it, and near a star the ship heats up.
2. **"Sharur A 3 is in the way, beacon guiding you around it"** means that there is room. The beacon leads you past the edge.
3. **"Path clear, beacon on Battuta Station"** with a chime means that the way is free. The station can be far behind you after flying away from a planet.

While your FSD charges beside a planet or star, the game may show an escape vector, which is a direction away from it. You then hear **"Beacon on escape vector"**. When you enter supercruise, the beacon can be silent for up to 4 seconds until the mod knows what is near the ship. On game versions other than 4.5.0.2 the mod estimates the planet's size from the scanner, and its warnings can come late.

## Around a planet

Two lines around a planet matter, and each planet has its own heights. On Dromi 3 a, orbital cruise begins at about 700 kilometers and the drop line is at about 25. Orbital cruise is a slower kind of supercruise. Below the drop line the ship glides if the nose is at a good angle, and otherwise drops to normal flight. The mod says "Entering orbital cruise", "Leaving orbital cruise" and "Passed the drop line" with the height of the line, and "Close to the drop line" when you sink towards it with the nose too flat or too steep for a glide.

1. Lock the surface settlement from Navigation and approach in Supercruise.
2. Follow the beacon (`Left Alt + C` if you switched it off). The mod says whether the port is on this side or on the far side of the planet. The beacon leads you around the planet if it must, and then to a point from which the descent has a good angle. At **"Descend now, beacon on Aitkins Hub"** it points down to the port. If you hear **"Ship inverted"**, roll the way it says until the tone stops, because upside down the beacon's "up" leads towards the ground. During Glide keep the nose between 7 and 57 degrees below the horizon. `Left Alt + P` reads your altitude and angles.
3. At **"Glide complete"** the mod says how far the port is and where your nose points. Bring the nose up to about level, approach within 7.5 km if you are farther away, request docking in `1` Contacts, and let the Docking Computer land you on the surface pad.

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

## Weapon range and the lock tone

In combat, a steady tone tells you that your gun is locked on and that its shots reach the ship. The tone gets louder as your hits get stronger.

Every gun has two distances. Up to the shorter one it does full damage. From there the damage falls evenly, and at the maximum range it is zero. The mod reads both from the guns in your active fire group.

- **Only ticks:** no gun in the group reaches the ship, or no gun is locked on yet. Fly closer and follow the ticks.
- **Quiet tone:** a gun reaches the ship, but its hits are weak. Keep closing in.
- **Tone at full volume:** a gun does full damage from here.

If the fire group has several guns, you hear one tone for all of them. Its volume follows the gun that does the largest share of its full damage at that distance. This is what you hear with a Pulse Laser and a Multi-Cannon in one group:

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
- "70 slower than target" means that the target flies 70 meters per second faster than you. "20 faster than target" means that you are the faster one. "Matched speed with target" means that the two are within 10. You hear this when you target a ship, when the comparison changes, and each time your own speed has settled after a change. To stay behind a ship that flies away from you, move the throttle until you hear "Matched speed with target".
- Every time your shots take another 10% off the target's hull, the mod says how much is left.

## Full Spectrum Scanner

The Full Spectrum Scanner (FSS) finds the planets, belts, and signal sources of a system from where you are. The keys below are those of the `EliteAccessKeyboard` preset. Tuning and aiming guidance needs game build 4.5.0.2.

1. In supercruise, set the throttle to zero (`X`) and switch the HUD to Analysis mode (`Shift+M`). Open the scanner with `'` (apostrophe).
2. If this system has not been scanned yet, the mod reads the game's prompt for the discovery scan. Hold `Space` until you hear "Discovery scan complete" with the number of bodies.
3. The mod says what is left, for example "Left to find: 1 icy body, 12 asteroid clusters".
4. Tune with `D` (up) and `A` (down). Short tones rise and fall with the tuner, and the mod says the type you are on and how many are left.
5. The mod leads you to the nearest signal of that type, for example "Signal 1, icy body, 14 left, 23 up". Turn with `J` (left), `L` (right), `I` (down), and `K` (up). The beacon ticks come from the signal's direction. The mod says the direction again when you stop turning, in tenths of a degree when you are close.
6. At "Centred", you also hear "matches", or whether to tune higher or lower. When it matches, press `E` to zoom in.
7. One zoom is often not enough. After "Zoomed in", the angles are larger, so center the signal again and press `E` again until the mod names what you found. If you hear "Adaptive zoom failed", center it more closely and try again. `Q` zooms out. "Outside the view, zoom out" means that the next signal is too far away to reach at this zoom.
8. Go on with the next signal. If you hear "5 more bodies not in the scanner's list yet", the game counts more bodies than it shows here. Small ones can show up only after you zoom in near them. In the wide view, "3 more here" means that other signals lie on top of this one.
9. Close the scanner with `Backspace`.
