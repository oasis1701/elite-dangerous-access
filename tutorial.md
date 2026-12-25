# EliteDangerousAccess — Live-Game Player Tutorial

> **Language / 언어:** English (default) | [한국어 (tutorial-kr.md)](tutorial-kr.md)  
> **Related Docs:** [README](README.md) | [Roadmap](docs/ROADMAP.md) | [Known Issues](docs/KNOWN-ISSUES.md)

This guide walks you through learning **Elite Dangerous** with **NVDA** and **3D spatial audio** by flying directly in the live game (**Solo Play**, Pilots' Federation starter district) rather than relying on the in-game Training mode. Every step below comes from real starter-district flights.

---

## 1. Why Learn in the Live Game Instead of In-Game Training?

Skip the built-in Pilot Assessment / Training Simulations and start directly in **Solo Play** inside the Pilots' Federation starter systems (`Matet`, `Sharur`, `Dromi`). Learning in live Solo mode is faster, clearer, and far more reliable:

1. **In-Game Training Omits Normal Flight Events:** During the built-in tutorial, Elite Dangerous does not report normal live events such as undocking, collecting cargo, mission updates, or incoming messages. Many of the mod's clearest spoken confirmations depend on those events.
2. **Training Objects Do Not Behave Like Normal Space:** The training obstacle rings do not show up in Navigation or Contacts, and the on-screen target marker disappears as soon as a ring enters a wide front window rather than dead center. Practice canisters are also missing from Contacts, and drifting outside invisible boundaries triggers forced control locks.
3. **Live Solo Play Is Safe for Beginners:** Your starter Sidewinder comes with an **Advanced Docking Computer**, **Supercruise Assist**, and a free replacement safety net on the Insurance / Redeploy screen. You earn real credits while practicing the exact controls you will use throughout the galaxy.

---

## 2. First Launch & Recommended Keyboard Preset

1. **Start NVDA and Open the Accessibility Launcher** by double-clicking `EliteDangerousAccess.bat`.
   - The launcher connects read-only to the game—you can start, pause, or close it anytime without closing Elite Dangerous.
2. **Choose Your Game Version and Launch Elite Dangerous:**
   - Switch to the **Elite Launcher** tab inside the accessibility launcher window, open Frontier Launcher via Steam (`Open Elite Launcher - Steam`), select your version in the **Game Version** list, and press Play. (If Elite Dangerous is already running, the mod attaches automatically.)
   - **If your account owns Odyssey:** Frontier Launcher defaults to `Elite Dangerous: Odyssey`, where a brand-new Commander begins in an on-foot tutorial instead of a ship cockpit. Select **Live `Elite Dangerous: Horizons`** (not `Legacy Horizons`) in the **Elite Launcher** tab before pressing Play. If you ever launch Odyssey on foot by mistake, the mod warns you right away—exit to desktop and choose **`Elite Dangerous: Horizons`** in the **Elite Launcher** tab (or under **VERSIONS** in Frontier Launcher).
3. **Choose Your Mod Language:** The launcher automatically matches your Windows language (English or Korean), and you can switch anytime in the launcher window.
4. **Apply the `EliteAccessKeyboard` v2 Preset (Strongly Recommended):**
   - Apply the `EliteAccessKeyboard` preset from the launcher. It backs up your existing keyboard settings and configures ship and SRV controls for keyboard-only play without touching game installation files. It keeps what you have set on a stick, throttle or gamepad, including reversed directions, dead zones and the throttle range. The game stores two inputs for each action, so the preset's key takes the first place and your button the second. If you had two buttons on the same action, the launcher names the action whose second button was replaced. Each time you apply the preset, a copy of the old file is saved next to it in the game's `Bindings` folder, with a name ending in `.bak`. The keys are:
     - **Right-Hand 3-Axis Rotation (no mouse drift):** `K` Pitch Up, `I` Pitch Down (as on a flight stick, the lower key pulls the nose up), `J` Yaw Left, `L` Yaw Right, `U` Roll Left, `O` Roll Right.
     - **Left-Hand 3-Axis Thrust & Throttle:** `W`/`S` throttle up/down, `A`/`D` lateral thrust left/right, `R`/`F` vertical thrust up/down, `X` 0% Stop, `Tab` Engine Boost; throttle presets on `Shift+1` (25%), `Shift+2` (50%), `Shift+3` (75% Supercruise 7-second deceleration), `Shift+4` (100%).
     - **Weapons, Targeting & Defense:** `Space` Primary Fire / Scan, `B` Secondary Fire, `T` Target Ahead, `H` Highest Threat, `,` / `.` Cycle Hostiles, `G` / `Shift+G` Cycle Ships, `Y` / `Shift+Y` Subsystems, `N` / `Shift+N` Fire Groups; defense keys on `Shift+X` Heat Sink, `Shift+C` Chaff, `Shift+V` Shield Cell, `Shift+B` ECM, `Ctrl+B` Scan Neutraliser.
     - **Navigation & Ship Toggles (right-hand toggles on `Left Ctrl` to avoid combat `Shift` conflicts):** `Ctrl+J` Frame Shift Drive (Jump / Supercruise), `Ctrl+H` Supercruise only (and SRV Recall/Dismiss Ship), `Ctrl+K` Target Next System in Route, `Ctrl+L` Landing Gear, `Ctrl+U` Hardpoints (and SRV Turret), `Ctrl+O` new Codex discovery (only while its message is on the screen); left-hand toggles `Shift+;` Cargo Scoop, `Shift+M` Combat/Analysis HUD Mode, `Shift+Z` Flight/Drive Assist, `Shift+Delete` Silent Running; maps on `` ` `` (grave) Galaxy Map and `\` System Map; `Z` Previous Page.
     - **Safety, SRV & NVDA Protection:** Unbinds **Jettison All Cargo**, bare `Left Shift`, and visual-only lights/night-vision keys that conflict with NVDA (`Insert` and Numpad), disables mouse drift, aligns SRV driving to `W`/`S`/`A`/`D` with `K`/`I` air pitch up/down, `F` vertical thrusters, `R` reverse, `N` / `Shift+N` fire groups, `Shift+M` Combat/Analysis HUD Mode, and `I`/`K`/`J`/`L` turret aim, sets FSS keys (`Space` scan, `E`/`Q` zoom, camera down `I`, up `K`, left `J`, right `L`) and DSS keys (`Space` fires a probe, `I`/`K`/`J`/`L` aim, `V` switches between the front and back of the planet), and moves fighter orders onto `Ctrl+5` through `Ctrl+-`.

### Keeping the Mod Up to Date

1. **Automatic & Manual Checks:** On startup, the launcher checks the GitHub `Latest` release automatically (toggle **Auto-check for updates on startup** in settings; enabled by default). You can also open the **Mod** tab and press **Check for Updates** anytime.
2. **Verified In-Place Updates (Portable Builds):** The updater detects both newer versions and newer same-tag hotfixes (comparing content/ZIP SHA-256 hashes and build timestamps without downgrading). It verifies GitHub downloads with Windows TLS (OS root CA, OCSP/CRL revocation check, strict GitHub host allowlist) and SHA-256 before replacing files in place, preserves `runtime/` (settings and logs), and rolls back automatically if replacement fails.
3. **No Game Interruption:** The updater asks for confirmation first and never steals focus while you are playing or when the launcher is in the background. After updating, only the launcher restarts while Elite Dangerous stays running.
4. **Read-Only Folders:** If installed in a read-only folder such as `Program Files`, Windows prompts for administrator approval (UAC) to swap the files, then relaunches the launcher with standard user permissions.
5. **Source Checkouts & CLI Check:** Source/Git checkouts are check-only—use `git pull` instead. For a read-only CLI check, run `python access.py --check-update` (exit code `0` up to date, `10` update available, `1` error).

---

## 3. Entering Solo Play & Getting a Feel for Ship Movement

1. On the Main Menu, use Arrow keys and `Enter`/`Space` to choose **Continue** -> **Solo Play**. (If you are creating a brand-new Commander, the mod reads the Commander name field, each step's position, the starting-package cards, the starting locations, the final licence summary, and confirmation dialogs; you can skip the starter tutorial when prompted or exit it from the pause menu into Solo Play.)
2. Once inside the cockpit, learn two flight habits early:
   - **Rotation Axis Speeds:** On a Sidewinder, **Roll** (`U` / `O`) is very fast (~120°/s—tap briefly), **Pitch** (`K` / `I`) is medium (~45°/s), and **Yaw** (`J` / `L`) is slow (~15°/s). For big turns, **roll so the target is at 12 o'clock or 6 o'clock, then pitch** instead of holding yaw for 10 seconds.
   - **`Tab` Boost Protection:** Engine Boost (`Tab`) sits right next to `Q`/`W`/`A`. Near stations or obstacles, or while landing gear or the cargo scoop is deployed, the mod blocks an accidental single tap and warns you (double-tap within 1.5 seconds only if you truly want to boost).

---

## 4. Essential Shortcuts & Cockpit Panels

### Cockpit Panels (Standard Game Keys)
- `1`: **External Panel** (Navigation, Transactions/Missions, Contacts).
- `2`: **Comms Panel** (Chat, Inbox, Social).
- `3`: **Role Panel** (Helm, SRV, Fighters).
- `4`: **Internal Panel** (Home, Modules, Fire Groups, Ship, Inventory/Cargo, Status).
- Inside panels: `Q`/`E` switch top tabs, Arrow keys move focus, `Space`/`Enter` selects, `Backspace`/`Escape` goes back.

### `/` Ship Dashboard (Quick Browsing + 23 Ship Controls)
- Press `/` (or Numpad `/`) to open the dashboard; press `Escape` or `/` to close.
- Use Left/Right arrows for categories, Up/Down arrows for items, and `Enter`/`Space` to hear details or trigger a ship control (landing gear, cargo scoop, hardpoints, FSD, power pips, lights, panel shortcuts, and more).
- Single-letter quick-read keys inside the dashboard: `F` Fuel, `S` Shields, `H` Hull & Heat, `P` Power Pips, `G` Ship Systems, `T` Target, `N` Navigation & FSD, `L` Location & Docking, `C` Cargo, `M` Missions, `W` Warnings, `R` Recent Comms, `A` Coordinates, `I` or `K` Help.

### One-Stroke Flight Hotkeys (`Left Alt` + Letter — Outside Dashboard)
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

### Prompts of the Ship
The cockpit display has a line in the middle that says what the ship is waiting for. The mod reads it in the game's own words when it stays for a second.

- "Throttle up to engage" means that the drive is charged and the ship is too slow.
- "Waiting in queue" means that the station lets other ships go first.
- "Slow down for auto dock" means that you are too fast for the docking computer.

### Object List (in the Cockpit)
The object list has everything a sighted pilot can notice around the ship. That is what the scanner shows, such as ships, stations, wakes, canisters, mining fragments and limpets, and the rocks of a ring, which the scanner never shows. Most things have the name that the game gives them, such as "High Energy FSD Wake" or "Canister (Gold)", and stations are called by their own name. Once you have scanned a ship to the end, you also hear its pilot, as in "Viper Mk IV, Joe O'Byrne, 1.4 km, ahead". In supercruise the list has the ships on the scanner and the stars, planets and moons that the scanner marks, as in "Sharur A 4, planet, 634 light seconds, ahead". Distances are in light seconds, or in megameters when something is close. In a system without population, a planet or moon that you have not scanned is listed without its name. It works on game version 4.5.0.2, while no panel is open.

1. `Page Down` and `Page Up`: Next and previous object, nearest first. You hear what it is, how far away it is and roughly where, such as "Large rock, 800 m, ahead, right and above, 2 of 14". A rock that your ship has mined out is called "Depleted large rock". So is one that was already empty when you hit it, once the game has told you.
2. `Ctrl + Page Down` and `Ctrl + Page Up`: Next and previous category. Empty ones are skipped.
3. `Shift + Page Down` and `Shift + Page Up`: Shorter and longer range. The steps are 1, 3 and 10 km and everything, and in supercruise 10, 100 and 1,000 light seconds and everything.
4. `Home`: Track the object with the beacon. Press it again on the same object to stop.
5. `End`: How far away the tracked object is, and roughly where.

The beacon is always on the last thing you picked. Targeting something in the game ends the tracking, and so do charging the Frame Shift Drive, docking, and going into or out of supercruise. During an interdiction the beacon leads to the escape vector. When the tracked object is gone, you hear that it is lost and what the beacon is on now. When the scanner can't be read for a few seconds, the beacon goes quiet and you hear "No scanner reading". It comes back by itself. Tracking does not target anything in the game.

The order stays the same while you step through the list, and is sorted again after 10 seconds without a key. The distance to a rock is an estimate of the distance to its surface. Rocks more than 10 km away are left out. In the cockpit these keys no longer change the range of the scanner display.

### Reading the Details Pop-Up Line by Line
Opening an entry in the Navigation list reads its facts and description in full. To hear them again one at a time:

1. `Left Alt + Down Arrow`: Next line. A line is one fact, such as "Has Rings: Yes", or one sentence.
2. `Left Alt + Up Arrow`: Previous line.

At the last or first line, the same line is read again. Focus stays on the pop-up's button, so `Space` still activates it. These two keys also read the open mission on the Mission Board, the goods in the Commodities Market and the summary on the Fire Groups tab, all described next. Everywhere else the game receives them.

### Reading a Mission
In the list of the Mission Board, each mission says its name, destination, and reward. Press `Space` to open one.

On the mission's page, `Left Alt + Down Arrow` and `Left Alt + Up Arrow` read the whole mission one line at a time. You hear the tasks, the threat level, the time left, the place, the cargo, and the reward. This works from every button on the page, including **Accept Mission**. Missions without a reward, such as "Conflict Training Area", have no details panel to move to, so these keys are the only way to read them.

### Buying and Selling Goods
The Commodities Market has a **Buy** tab with the goods this station sells, and a **Sell** tab with the goods it takes. The mod says the category when it changes, and then the item.

- On the **Buy** tab you hear "Scrap, buy for 111 credits, supply 9,572, profit 160". Supply is how many units the station has. Profit is what you would make on one unit at the galactic average price. The **Profit** button lets you compare with one station instead, and "no price to compare" then means that this station does not trade the item.
- On the **Sell** tab you hear "Coffee, sell for 1,743 credits, demand 205, profit 320, mission needs 2". Demand is how many units the station wants. "No real demand, sold here" means that the station sells the item itself and pays little for it. Goods on this tab are not for sale here. "Mission goods sell with care" means that you carry goods a mission needs, so do not sell them.

`Left Alt + Down Arrow` and `Left Alt + Up Arrow` read the details of the item one line at a time. Stations that sell it come first, such as "Produced By Matet, 12.58 light years, Coelho Station, costs 1,297 credits". Stations that buy it follow. This is how you find out where to buy goods for a mission.

Press `Space` on an item to open the window for buying or selling it.

1. The focus starts on the amount. `Right Arrow` and `Left Arrow` change it, and you hear the amount and the total, such as "1 of 2, 1,744 credits". When you sell, it also says what you make compared with the price you paid, such as "862 credits Profit".
2. `Down Arrow` moves to **Buy** or **Sell**, and `Space` confirms.
3. The right side of the window lists stations. "Stations that buy it" says what each one pays, and "Stations that sell it" says what each one charges. `Space` on a station shows it on the galaxy map. You don't need this side to buy or sell.

### Setting Up Fire Groups
A fire group decides what your two triggers do. `Space` is primary fire and `B` is secondary fire. You can have up to eight groups, and `N` and `Shift+N` switch between them while you fly.

Open the Internal Panel with `4` and press `E` until you hear "Fire Groups". The tab is a grid. Each row is one weapon or scanner, and each column is one group.

1. `Up Arrow` and `Down Arrow` move between weapons and scanners. `Left Arrow` and `Right Arrow` move between groups.
2. Each cell says the name, the size and rating, the group, and the trigger, such as "First Pulse Laser, 1G, group A, primary fire". "Empty" means the weapon does nothing in that group. "First" and "Second" are added when you have several of the same weapon, in the order of the list.
3. `Space` changes the cell from empty to primary fire, then to secondary fire, then back to empty. You hear only the new value.
4. The last column says "new group". Putting something in it creates that group.
5. `Left Alt + Down Arrow` and `Left Alt + Up Arrow` read a summary one line at a time. It says what is on each trigger in each group, and then what is not assigned to any group.

### Weapon Range and the Lock Tone
In combat a steady tone tells you that your gun is locked on and that its shots reach the ship. The tone gets louder as your hits get stronger.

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

### Global Controls
- `Ctrl + Alt + F9`: Accessibility help.
- `Ctrl + Alt + F10`: Repeat last announcement.
- `Ctrl + Alt + F11`: Switch speech verbosity (quiet, normal, verbose).
- `Ctrl + Alt + F12`: Stop the mod while keeping Elite Dangerous running.

---

## 5. Your First Real Flight Loop (Undock -> Jump -> Supercruise -> Dock)

Practice this loop between `Matet` (`Coelho Station`) and `Sharur` (`Archias Port`):

1. **Undock:** In the docked station menu, select **Auto Launch** (or **Launch**). Wait until you hear undocking complete and mass-lock clear.
2. **Plot a Route:** Press `` ` `` to open the Galaxy Map (see Section 6) and plot a route to `Sharur`, or pick a nearby system directly from `1` External Panel -> Navigation.
3. **Check FSD Readiness & Jump:** Press `Left Alt + R` to verify landing gear, cargo scoop, and hardpoints are stowed and mass-lock is clear. Press `Ctrl+J` to charge the Frame Shift Drive.
   - If the target system is behind you or off-center, follow the 3D alignment beacon and FSD alignment cues until you are centered on the destination. You aim yourself, the mod does not steer for you. When you hear "Jump target aligned", you are pointing at the star.
4. **Post-Jump Star Safety:** Right after arriving at the destination star, the mod automatically cuts throttle to **0% (`X`)** and turns on the 3D directional beacon. It says **"Arrived at star, throttle zero"**. You turn the ship yourself. With a destination or a next jump, **"Beacon guiding you around the star"** leads you past it on the side of your destination. Without one, **"Beacon guiding you away from the star"** leads you the shortest way out. **"Path clear"** then names what the beacon points at, or says **"no destination"** before the beacon goes silent.
   - **Audio Polarity:** Follow the **3D compass ticks** described in step 5 (when `Left Alt + C` is on) toward safety. With `Left Alt + C` off there is no guiding sound, only the spoken warning with the way to steer.
   - **Safe-Heat Fuel Scooping:** While actively scooping fuel in supercruise with verified heat **below 68%** and no overheating, `IMPACT`, or obscured target warning, automatic star-evasion speech and beacon detours relax into a calm, low-volume star-position soundscape so you can hold course and scoop smoothly. Full evasion resumes immediately if heat reaches **68%+**, heat telemetry is unavailable, overheating/`IMPACT`/obscured warnings trigger, or you stop scooping (and FSD-charge thermal warnings remain active whenever scooping).
   - The **star rumble/crackle soundscape** marks where the star itself sits—always steer **away** from it until you hear **"Path clear"**, and keep the star behind/clear before throttling up or charging FSD.
5. **Select Station & Fly Supercruise:**
   - Open `1` External Panel -> Navigation, pick your destination station (for example, `Archias Port`), and choose **Lock Destination** (or **Lock and Supercruise Assist** if equipped).
   - The 3D compass beacon is on by default, and `Left Alt + C` switches it off and on. It ticks from the direction of your target, or of your destination if nothing is targeted, and the kind of tick tells you what to do:
      - **Two quick rising notes:** the destination is above your nose. Pitch up.
      - **A lower ping:** it is below your nose. Pitch down.
      - **A hollow "beep beep":** the height is right. Turn left or right, towards the sound. This one keeps the same pace.
      - **A short, rough buzz:** it is behind you. The tick after the buzz says whether it is also above or below. A buzz alone means either way will bring you round.
      - The above and below ticks go from about one a second to 20 a second as you near the right height. When you are lined up dead ahead, a rising two-tone chime plays and the beacon goes quiet. In supercruise you have to be within 4 degrees for the chime, which is close enough for Supercruise Assist to take over, and the ticks come back beyond 5 degrees.
      - In combat the beacon follows your targeted ship with the same sounds. When your gun locks on and the ship is in its range, a steady tone replaces them until the gun lets go. The tone comes from the ship's side, and the above and below ticks carry on softly under it. It gets louder as your hits get stronger, as "Weapon Range and the Lock Tone" in Section 4 explains.
   - Accelerate to 100% (`Shift+4`). Listen for the figure **"seconds at current speed"**, which is the distance divided by your speed right now. Sighted pilots read the same figure on screen and keep it near **7**. It is a speed check. The ship slows all the way in, so the figure stays near 7 for up to a minute on a good approach. Ease the throttle back at **"Slow down"** (about 75%, or `Shift+3`, is a good start) and hold it once you hear **"Speed is right"**. At **"Too fast"**, cut the throttle to zero (`X`) until your speed is right again. It also says the distance as you pass 1 light second, then 100, 10, 5 and 1 megameters, then 500 kilometers. It stays silent while Supercruise Assist is flying.
   - When you hear **`Press Left Ctrl+J to disengage`** (within 1 Mm and under 1 Mm/s), press `Ctrl+J` to drop into normal space near the station.
6. **Approach & Dock:**
   - Fly toward the station (use `Left Alt + C` or `Left Alt + D` anytime). As soon as you pass within **7.5 km**, the mod announces docking request range.
   - Open `1` External Panel -> press `E` twice to reach **Contacts** -> select the station -> **Request Docking**.
   - Once docking is granted, cut throttle to **0% (`X`)** to let the **Advanced Docking Computer** land automatically, or use `Left Alt + L` for live landing-pad alignment cues (inside stations as well as on exterior outposts and surface pads).

---

## 6. Using the Galaxy Map & System Map

- Press `` ` `` for the **Galaxy Map** or `\` for the **System Map**.
- **Searching and Plotting Routes:**
  1. Move to the **Search** icon on the left bar and activate the search box. While the Galaxy Map (or Comms / any text input field) is open, the `/` dashboard pauses automatically so your keystrokes go straight into search.
  2. Type a system name (such as `Sharur` or `Matet`), press `Enter`, then move down to the search result and choose **Plot Route** on the right-hand bar.
- **Browsing Map Modes & Filters:**
  - Open **Map Mode** on the left bar to filter by **Pilots' Federation**, **Allegiance**, **Economy**, **Star Type**, **User Data**, and more. Each button announces its label and current filter setting.
  - Moving across stars in the map announces nearby system info cards.
- Press `Escape` or `` ` `` to return to the cockpit.

---

## 7. Learning Missions Step by Step (Recommended Order)

Inside any starter station, open **Starport Services** -> **Mission Board** and try these four mission types in order:

### Stage 1: Data Courier Missions (Best First Mission)
- Pick **Courier Job Available** missions between `Matet`, `Sharur`, and `Dromi`.
- They require **0 cargo space** and zero combat. Take 1–3 missions heading to the same station, jump there, dock, open **Mission Board** -> **Completed Missions**, and turn them in for credits.

### Stage 2: Source & Return / Commodity Missions
- Example: missions asking you to buy and deliver a commodity such as `Basic Medicines`.
- Find a station that sells the goods, as described under "Buying and Selling Goods" in Section 4. There, open **Commodities Market**, buy the required tons, check your hold in `4` Internal Panel -> **Inventory** -> **Cargo**, and fly back.
- Do not sell the goods in the market there. Open the **Mission Board** and press `Down Arrow` past "No completed missions" to **Mission Depot**. The board says "Mission Depot, 1" first when it opens and there is something to hand in. Press `Space`, choose the mission, and press `Space` again.
- You hear "Deliver Items, Items Delivering 0 / 2". Move to **Confirm**, raise the amount with `Right Arrow`, and press `Space`. The reward comes up right away. Press `Space` on it to complete the mission.

### Stage 3: Salvage & Cargo Scoop Missions (e.g., `Encrypted Data Storage`)
This is the best way to practice normal-space maneuvering and 3D cargo-scoop audio:
1. Accept 1–3 legal **Encrypted Data Storage Salvage Operation** missions (usually in a neighboring starter system such as `Sharur`).
2. Jump to the target system. Open `1` External Panel -> **Navigation** and look for a blue **Mission Signal Source** (if none appear, drop at the **Nav Beacon**, target the physical Nav Beacon in Contacts, and point at it for a few seconds to reveal the signal sources).
3. Supercruise to the **Mission Signal Source** using the 7-second rule and drop with `Ctrl+J` when you hear `Press Left Ctrl+J to disengage`.
4. In normal space, open `1` External Panel -> **Contacts** and select **`Canister (Encrypted Data Storage)`** (ignore unrelated floating canisters such as `Grain` unless you want them).
5. Deploy the **Cargo Scoop** (`Shift+;`) and keep your speed low (`Shift+1` 25% throttle, **under 40 m/s** so you do not destroy the canister on impact).
6. Follow the **3D audio beacon** (`Left Alt + C`):
   - Even when the canister is behind you or outside the front scoop cone, the beacon tracks it smoothly in full 360°.
   - As the canister enters your front scoop cone, follow the fine alignment cues and distance callouts (`100m`, `50m`, `25m`) straight into the scoop.
7. When you hear **`Encrypted Data Storage` collected, mission cargo** and **`Mission Redirected`** (back to `Matet / Coelho Station`), retract the Cargo Scoop (`Shift+;`).
8. You can double-check your hold in `4` Internal Panel -> **Inventory** -> **Cargo** (each row reads item name, tons, average price, and `Mission` tag—matching mission items are numbered `1st`, `2nd`, `3rd`). Return to the station and turn in your completed missions.

### A planet or star between you and a far destination

The compass points straight at your destination, even through a planet or a star. If you fly into its surroundings, the game throws you out of supercruise with "Emergency stop - too close!". The beacon and two spoken lines help you past it. They need the beacon switched on (`Left Alt + C`).

1. **"Sharur A 3 is in the way, beacon guiding you away first"** means that the planet or star is too close for a turn. The beacon points straight away from it. Keep the beacon ahead and fly at full throttle, because flying slowly keeps you beside it, and near a star the ship heats up.
2. **"Sharur A 3 is in the way, beacon guiding you around it"** means that there is room. The beacon leads you past the edge.
3. **"Path clear, beacon on Battuta Station"** with a chime means that the way is free. The station can be far behind you after flying away from a planet.

While your FSD charges beside a planet or star, the game may show an escape vector, which is a direction away from it. You then hear **"Beacon on escape vector"**. When you enter supercruise, the beacon can be silent for up to 4 seconds until the mod knows what is near the ship. On game versions other than 4.5.0.2 the mod estimates the planet's size from the scanner, and its warnings can come late.

### Stage 4: Planetary Surface Ports (e.g., `Dromi 3 a / Aitkins Hub`)

Two lines around a planet matter, and each planet has its own heights. On Dromi 3 a, orbital cruise begins at about 700 kilometers and the drop line is at about 25. Orbital cruise is a slower kind of supercruise. Below the drop line the ship glides if the nose is at a good angle, and otherwise drops to normal flight. The mod says "Entering orbital cruise", "Leaving orbital cruise" and "Passed the drop line" with the height of the line, and "Close to the drop line" when you sink towards it with the nose too flat or too steep for a glide.

1. Lock the surface settlement from Navigation and approach in Supercruise.
2. Follow the beacon (`Left Alt + C` if you switched it off). The mod says whether the port is on this side or on the far side of the planet. The beacon leads you around the planet if it must, and then to a point from which the descent has a good angle. At **"Descend now, beacon on Aitkins Hub"** it points down to the port. If you hear **"Ship inverted"**, roll the way it says until the tone stops, because upside down the beacon's "up" leads towards the ground. During Glide keep the nose between 7 and 57 degrees below the horizon. `Left Alt + P` reads your altitude and angles.
3. At **"Glide complete"** the mod says how far the port is and where your nose points. Bring the nose up to about level, approach within 7.5 km if you are farther away, request docking in `1` Contacts, and let the Docking Computer land you on the surface pad.

### Finding Every Body in a System (Full Spectrum Scanner)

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

---

## 8. Emergencies, Recovery & Safe Habits

- **`PROX` & Obstacle Recovery:** If you hear `PROX` or your speed drops to `0` while throttle is up, stop forward thrust (`X`), reverse briefly, turn away using the obstacle avoidance callout, and then fly forward again. In normal space the beacon stays on your target or destination and does not lead around obstacles. A hum comes from the side where the obstacle is, and the spoken warning says how far away it is and which way to turn, for example "Obstacle ahead, 390 meters, evade up". It warns once more when the game says the obstacle is close. "Reverse throttle" means a flat surface is close in front of you.
- **Interdiction:** If an NPC interdicts you in Supercruise, either follow the automatic 3D escape-vector beacon or cut throttle to **0% (`X`)** to submit (giving a much shorter FSD cooldown), put power pips into Systems and Engines, boost away, and jump (`Ctrl+J`) as soon as cooldown clears.
- **Space Combat & Survival:** Press `Left Alt + T` for your target and weapon/hardpoint/fire-group status, `Left Alt + H` for shields/hull/heat, `Left Alt + E` for hostile ship count, bearing, and distance, and `Left Alt + B` for nearby stars/bodies and 3D radar contacts (heat, oxygen, and interdiction alerts speak automatically). To aim, target a ship, turn on the 3D beacon with `Left Alt + C` and deploy hardpoints with `Ctrl+U`. The beacon guides you to the ship with the same ticks as in navigation (see step 5 of Section 5). Until the gun locks on, a chime and then silence mean you are lined up, so fly closer. A steady tone means your gun is locked on and reaches the ship, so you can fire. It gets louder as your hits get stronger (see "Weapon Range and the Lock Tone" in Section 4). For a gimballed gun it is the same signal sighted pilots get, when the game moves the gun's sight onto the target. The tone comes from the side the ship is on, so turn towards it to keep the ship in front. The above and below ticks play softly under it until the height is right. When you are on the ship's tail, a lower note joins the tone. The gun turns by itself, so the ship does not have to be straight ahead, and the tone plays until the gun lets go. With a fixed gun the mod works the lock out from where the ship's nose points, and the range counts in the same way. With hardpoints out, the mod says "2 kilometers", "1 kilometer" and "500 meters" as you close in, so you know when to slow down. It also says "Coming at you" when the ship ahead flies towards you, which means a short pass, and "On its tail" when you are behind it and can keep firing. With a ship targeted, even with hardpoints in, it says "Blue zone" when your speed enters the blue part of the speed gauge, where the ship turns best, and "Below blue zone" or "Above blue zone" when you are slower or faster than that. The game sets where the blue zone starts and ends, and it gets wider when you put more power into engines. The mod also compares your speed with the target's. "70 slower than target" means the target flies 70 meters per second faster than you, "20 faster than target" means you are the faster one, and "Matched speed with target" means the two are within 10. You hear this when you target a ship, when the comparison changes, and each time you have changed your own speed and it has settled. To stay behind a ship that flies away from you, move the throttle until you hear "Matched speed with target". When the tone stops, follow the ticks again. The beacon does not say angles such as "left 71 degrees" while a ship is targeted, so press `Left Alt + G` when you want them. Every time your shots take another 10% off the target's hull, the mod says how much is left.
- **Ship Destruction (Insurance / Redeploy):** If your ship is destroyed, the mod reads the full Insurance / Redeploy screen—review your rebuy cost and choose **Redeploy** to respawn at your last station with your insured ship.
- **Exiting Cleanly:** Press `Escape` -> **Exit to Main Menu** (or **Exit to Desktop**). Closing the accessibility launcher (`Alt+F4`) always leaves Elite Dangerous running safely.
