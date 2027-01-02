# Elite Dangerous Access

This mod lets blind players play **Elite Dangerous** on Windows with the **NVDA** screen reader, a keyboard and 3D sound. It reads the menus and the ship's instruments, and it guides you with sounds that come from the direction you have to fly.

This is oasis1701's version of the mod. It began as a copy of [sheldon-im/elite-dangerous-access](https://github.com/sheldon-im/elite-dangerous-access), and the two now differ in keys, sounds and features. It has no download yet. Testers let an AI assistant build it on their PC, which the next section explains.

You fly the ship yourself. The mod reads the game's memory and its log files, and it changes neither the memory nor the installed game. It presses keys for you in only a few cases, listed under [Keys the mod presses](#keys-the-mod-presses).

## Install it with an AI assistant

You need Windows 10 or 11 (64-bit), NVDA, Elite Dangerous, and an AI assistant that can run commands on your PC, such as Claude Code. Give the assistant this text:

```
Set up the Elite Dangerous accessibility mod on my PC from
https://github.com/oasis1701/elite-dangerous-access
Follow "Setup steps for the assistant" in its README. I use NVDA.
Ask me before you install anything.
```

The assistant may have to install Git, uv and Microsoft's C++ build tools. The build tools are the largest part, with a download of several gigabytes.

When it is done, start NVDA and open `EliteDangerousAccess.bat` in the mod's folder. Then go through the [tutorial](tutorial.md), which starts with the settings and leads you to your first paid missions.

If you have a flight stick, tell the assistant. It asks about one at the end of the setup anyway, and then helps you assign the stick's movements and buttons. You keep all the keyboard keys. You can also do this later, as [Use a flight stick](tutorial.md#use-a-flight-stick) in the tutorial explains.

Do not download the ZIP from the original project's releases. That is the other version, and the tutorial here does not fit it.

## Update it

Give your assistant this text:

```
Update my Elite Dangerous accessibility mod. Follow "Update steps for the
assistant" in its README, and tell me what is new.
```

Your settings stay as they are, and the game can stay open.

## Start and stop the mod

- `EliteDangerousAccess.bat` opens a window with the settings. It can also open the game's launcher through Steam and start the game. If the game is already running, the mod connects to it.
- `StartMod.bat` starts the mod without a window, so it is not in the `Alt+Tab` list. Open the same file again to restart it.
- `Ctrl+Alt+F12` turns the mod off. The game stays open.

If you own Odyssey, choose **Elite Dangerous: Horizons** as the game version, because the mod can't guide you on foot. Do not choose Legacy Horizons.

## First keys to know

These belong to the mod. Use the **left** `Alt` key.

- `Left Alt + Down Arrow` and `Left Alt + Up Arrow` read more about a screen, one line at a time.
- `Left Alt + R` reads your system, fuel and route, and whether the ship can jump.
- `Left Alt + D` reads your destination and its distance.
- `Left Alt + G` says which way to turn.
- `Left Alt + H` reads shields, hull and heat.
- `Left Alt + C` switches the beacon off and on.
- `Page Down` and `Page Up` go through the objects around your ship, and `Home` puts the beacon on one.
- `/` opens the ship dashboard, with the state of the ship and its switches.

The [reference](docs/REFERENCE.md) has all keys. The mod also comes with key settings for the game that avoid conflicts with NVDA. You apply them on the **Mod** tab, and your old settings are backed up first.

## Supported activities

The menus and most of the guidance need game version 4.5.0.2. With this version of the mod, a player using NVDA has finished courier, salvage, delivery, and source and return missions, traded goods, and landed at a planet port. [Confirmed activities](docs/CONFIRMED-ACTIVITIES.md) has the list. The mod supports more than has been confirmed, and combat in particular still needs testers.

- Menus and stations. The mod reads the main menu, the options, the cockpit panels, the Codex and the station services, such as the Mission Board, the Commodities Market, Outfitting and the Shipyard.
- Maps. You can search the Galaxy Map, plot routes, and walk from star to star with `Ctrl` and the arrow keys. On the System Map you can walk through the planets and stations or search them, and plot a route straight to a station.
- Flight. A beacon ticks from the direction of your destination and tells you by its sound whether to go up, down or to the side. It leads you around stars, planets and rings in supercruise. Spoken prompts tell you when to slow down and when to drop out.
- Objects around you. A list names ships, stations, canisters, wakes and the rocks of a ring, with distance and direction. The beacon can track any of them.
- Docking and landing. A docking computer can land you at stations and planet ports. On open ground, `Left Alt + N` finds a flat place and leads you to it.
- Driving an SRV. The mod leads you across the ground, warns of edges and walls, plans routes around them, and helps you aim the turret. The game's advanced SRV training has been finished with it.
- Exploration. Spoken directions and tones help you find the bodies and signals of a system with the Full Spectrum Scanner.
- Combat. You aim by sound. A steady tone means that your gun is locked on and reaches the target, and it gets louder as your hits get stronger. Nobody has reported finishing a combat mission yet.

## Not supported yet

- Walking on foot in Odyssey.
- Mapping planets with the Detailed Surface Scanner.
- Asteroid mining. The object list finds rocks, fragments and limpets, but nothing guides you through the work.
- Flying through the entrance of a closed station by hand. Keep a docking computer for those stations.
- The wave scanner and jumps in the SRV.
- The game's GalNet news and most Powerplay screens.
- Screen readers other than NVDA, Linux, and the Legacy version of the game.

When Frontier updates the game, menus and guidance by sound can stop working until the mod is updated too. The mod tells you what is missing. Announcements that come from the game's log files go on, such as those about missions and docking. [Known issues](docs/KNOWN-ISSUES.md) has more on this.

## Keys the mod presses

- After a jump it sets the throttle to zero, so that you don't fly into the star. You can switch this off with **Post-Jump Star Avoidance** on the **Mod** tab.
- With the cargo scoop out and the beacon on, it helps to steer onto a canister that is roughly ahead.
- It turns the ship towards the escape vector when the game shows one near a planet while the drive charges.
- `Ctrl+Enter` on the Galaxy Map moves the map to the star you walked to. On the System Map it moves the pointer to the planet or station you chose.
- It presses the key of a ship switch that you choose in the dashboard.

It also holds back a single press of the boost key near stations and with the landing gear or the cargo scoop out. A second press right after it goes through.

## Data sharing

The mod can send market and system data to the [Elite Dangerous Data Network](https://eddn.edcd.io), which sites such as Inara and Spansh use. This is off until you tick **Share anonymized market and system data with EDDN** on the **Mod** tab. An anonymous code is sent in place of your Commander name.

## Report a problem

Open an [issue in this repository](https://github.com/oasis1701/elite-dangerous-access/issues), or ask your assistant to write one and read it to you before it is posted. Say where you were in the game, which key you pressed, what you heard, and what you expected.

Issues are public. Do not attach the files from the `runtime` folder, because they record what happened in your game.

## Setup steps for the assistant

These steps are for an AI assistant that installs the mod for a player who uses NVDA. Run the commands in PowerShell.

1. Check for Git, uv, and the Visual Studio 2022 Build Tools with the "Desktop development with C++" workload. Tell the player what is missing and ask before you install it. The packages for winget are `Git.Git`, `astral-sh.uv` and `Microsoft.VisualStudio.2022.BuildTools`. The build tools also need `--override "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"`. Open a new terminal afterwards, so that the new commands are found.
2. Ask where the mod should go. Choose a folder that needs no administrator rights, so not `Program Files`.
3. Clone and build it. The default branch, `my-build`, is the right one. uv downloads Python 3.11 by itself if it is missing.

   ```powershell
   git clone https://github.com/oasis1701/elite-dangerous-access.git
   cd elite-dangerous-access
   uv sync --python 3.11
   powershell -ExecutionPolicy Bypass -File native/build.ps1 -Test
   powershell -ExecutionPolicy Bypass -File runner/build.ps1
   ```

4. Check that `native/build/elite-native-collector.exe` and `build/runner/desktop-helper.exe` exist. The second script can print that `vswhere.exe` is not recognized and still succeed.
5. Tell the player that `EliteDangerousAccess.bat` starts the mod, and give the full path of the folder. Offer a desktop shortcut.
6. Read [tutorial.md](tutorial.md), [docs/REFERENCE.md](docs/REFERENCE.md) and [docs/CONFIRMED-ACTIVITIES.md](docs/CONFIRMED-ACTIVITIES.md), so that you can answer questions about playing.
7. Offer to open the [tutorial on GitHub](https://github.com/oasis1701/elite-dangerous-access/blob/my-build/tutorial.md) in the browser, where NVDA finds its headings and lists.
8. Ask whether the player has a flight stick and wants help with it. If so, follow [docs/FLIGHT-STICK.md](docs/FLIGHT-STICK.md).

Guide the player with keys and with what they will hear. Do not describe where something is on the screen.

## Update steps for the assistant

1. Note the current commit with `git rev-parse HEAD`.
2. Close the mod with `.\StartMod.bat --stop`, because Windows can't replace files that are in use. The game can stay open.
3. Run `git pull --ff-only`, then `uv sync --python 3.11`. If git refuses because files were changed here, show the player what changed and ask before you discard anything.
4. If `native/collector.cpp` changed, run `native/build.ps1 -Test` again. If `runner/desktop.cpp` changed, run `runner/build.ps1` again. Use the commands from the setup steps.
5. Start the mod again with `StartMod.bat`, or with `EliteDangerousAccess.bat` if the player wants the window.
6. Read all commits since the one you noted. Explain in plain words what the player will hear or do differently, which keys are new or changed, and what was fixed.

## Contributing

Send pull requests to the `my-build` branch. Say what changes for the player, what they will hear, and whether anyone has tried it in the game. The tests run on GitHub for each pull request. The [developer guide](developer-guide.md) describes the code. [AGENTS.md](AGENTS.md) and [CODE-QA.md](CODE-QA.md) hold the rules of the original project and apply to changes that are offered there.

The [Korean README](README-kr.md) and the other Korean pages describe an older state of the mod, and their download link leads to the original project. 한국어 문서는 이전 버전을 설명합니다.

## Credits

- The original project is [Elite Dangerous Access by sheldon-im](https://github.com/sheldon-im/elite-dangerous-access). This version is built on it.
- [BlindGuyNW](https://github.com/BlindGuyNW) contributed the guidance for the Full Spectrum Scanner and the walk from star to star on the Galaxy Map.
- The original mod was developed with help from Google Gemini models, and this version with help from Claude.

## License

The source code is under the GNU General Public License, version 3 or later. See [LICENSE](LICENSE). The mod uses the packages listed in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

Four sounds in `src/elite_access/assets/soundscape` were made with ElevenLabs and are not under that license. [ATTRIBUTION.md](src/elite_access/assets/soundscape/ATTRIBUTION.md) names them and their terms.
