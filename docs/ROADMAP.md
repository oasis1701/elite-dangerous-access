# EliteDangerousAccess — Roadmap & Planned Features

> **Language / 언어:** English (default) | [한국어 (ROADMAP-kr.md)](ROADMAP-kr.md)  
> **Related Docs:** [README](../README.md) | [Known Issues](KNOWN-ISSUES.md) | [Player Tutorial](../tutorial.md)  
> **Last Updated:** 2026-12-30

---

## 1. What Guides This Mod

Every update follows four simple commitments:

1. **Instant Response:** Menus, ship switches, dashboard controls, and flight warnings speak right away with minimal delay.
2. **Faithful In-Game Text:** Menus, station services, and HUD warnings keep the game's actual labels rather than guessing or rewriting them.
3. **Read-Only & Full Manual Control:** The mod only reads game state to deliver speech, braille, and 3D audio—you always fly your ship yourself.
4. **English & Korean Support:** Mod announcements, launcher controls, and all documentation stay in sync in both English and Korean.

---

## 2. Playable Today

Everything below is available now in the Live ship game (**Elite Dangerous: Horizons** and **Odyssey** while in your ship):

1. **Menus, Maps & Station Services:**
   - Main Menu, Options and key bindings, New Commander setup, all four Cockpit Panels, Station Services (**Mission Board**, **Commodities Market**, **Outfitting**, **Shipyard**, **Contacts**, **Livery**, **Codex**), **Galaxy Map** and **System Map** (system search, route plotting, filters, system cards), and the Insurance / Redeploy screen.
2. **Flight, Hyperspace & Supercruise:**
   - 3D directional audio beacon for destinations and cargo scooping, 3D proximity and obstacle soundscapes, Supercruise 7-second deceleration coaching, `SAFE DISENGAGE READY` alerts, route and fuel checks, and automatic post-jump star safety (0% arrival dethrottle + automatic 3D beacon).
   - Full Spectrum System Scanner (`FSS`): speech, beacon ticks, and tones for tuning, aiming, and identifying the signals of a system.
3. **Docking & Planetary Surface Ports:**
   - 7.5 km docking-range callouts, smooth **Advanced Docking Computer** use, manual landing-pad alignment (`Left Alt + L`) inside stations and on exterior pads once docking is granted, and planetary **Orbital Cruise**, **Glide**, altitude/gravity, and horizon audio cues for surface starports.
4. **Manual Space Combat & Emergencies:**
   - 3D beacon ticks that guide your aim and a steady firing-cone lock tone, customizable combat sound effects, 3D audio for nearby ships, shield/hull/heat/module alerts with active defense key hints, interdiction guidance, and accidental `Tab` boost protection.
5. **Controls, Accessible Launcher & Portable Download:**
   - `/` ship dashboard with 23 ship controls, `Left Alt` flight shortcuts, `EliteAccessKeyboard` v2 preset designed to avoid NVDA conflicts, integrated **Elite Launcher** tabs (Steam launch, direct game-version selection, updates and file validation, launcher settings, and launcher GalNet news), and a ready-to-run Windows portable ZIP.
6. **Optional Community Data Sharing (EDDN — Off by Default):**
   - A single accessible checkbox in the launcher (`Share anonymized market and system data with EDDN`, shortcut `Alt + E`), **strictly off by default** so nothing is sent unless you opt in.
   - When turned on in Live play, shares anonymized system, station, market, outfitting, and shipyard updates—never your Commander name or personal logs—to help keep **Inara**, **Spansh**, and **EDSM** up to date without needing a separate uploader app.

---

## 3. Currently In Development

1. **Odyssey On-Foot Gameplay (Separate Active Branch):**
   - Being built separately and not yet included in the main release.
   - Planned features: walking around station hangars and concourses with 3D spatial guidance, obstacle and path cues, elevator/terminal/NPC markers, suit status and vitals, and smooth switching between your ship and on-foot play.
2. **Expanded Space Combat & Subsystem Targeting:**
   - Refining manual audio combat for larger multi-ship live-galaxy fights, adding a clear speech/audio flow for targeting subsystems (power plant, drives, FSD), and sharpening shield-cell, heatsink, and chaff alerts.
3. **Full Manual Docking (Exterior Mail-Slot Entry):**
   - Expanding manual docking cues (`Left Alt + L`) beyond landing-pad alignment to include lining up with the exterior of enclosed stations and flying through the mail slot without a Docking Computer.
4. **Open-Terrain Planetary Landings:**
   - Tuning planetary surface landing cues so you can touch down safely on rough open terrain away from surface starports.
   - `Left Alt + N` finds flat ground near the ship and leads you there, see [Finding flat ground](REFERENCE.md#finding-flat-ground).
   - Later: a list of several flat spots with distance and slope, so that you can choose one yourself, for example near a rock or a settlement.

---

## 4. Planned Gameplay Activities

Blind pilots should be able to join the activities that sighted players do today. The order below follows Luriant's to-do list, a progression guide on Reddit that many players use, and what the mod can already do. It can change when a test shows that something needs more or less work.

1. **Tests of What May Already Work:**
   - Nobody has reported finishing these with this version of the mod. Each one needs a test in the live game first, and then fixes for whatever is missing.
   - Collecting materials at High Grade Emissions and from scans of ships. The object list names materials, the beacon can track them, and the mod says what you collected. It does not say how many you have now, or how long a signal source will last.
   - Refuelling at a star with a fuel scoop.
   - Selling exploration data, which also raises your reputation for system permits.
   - A Community Goal, from joining it to collecting the reward.
   - A combat mission.
2. **Station Screens for Better Ships:**
   - Engineer workshops, material traders, technology brokers, and Community Goals. The list of engineers on the Internal Panel is readable already.
   - Materials that you receive as a mission reward. When a mission is completed, the mod says only the credits.
3. **Material Sites on Planets:**
   - The beacons at the Jameson Crash Site for data, and Brain Trees for raw materials.
   - Guidance to a latitude and longitude on a planet, first in the ship and then in the SRV, for places that the game does not offer as a destination.
4. **Surface Mapping (DSS):**
   - Audio and speech guidance for Detailed Surface Scanner (`DSS`) probe aiming and mapping coverage. Mapping a ring also shows where to mine.
5. **Laser Mining:**
   - Keeping the laser on the rock and within range, and how many limpets are left.
   - The mod already says what a prospector limpet finds in a rock. The object list has rocks, mined-out rocks, fragments with their contents, and limpets. The refinery bins and the restocking of limpets are readable.
6. **Guardian Sites:**
   - Finding your way around the ruins, the structures and drones to shoot, and the terminal, mainly to unlock the Guardian Frame Shift Drive Booster. This builds on the SRV guidance and on the guidance to coordinates.
7. **Surface Recon Vehicle (SRV):**
   - Wave Scanner sound and speech guidance, jumps, and surface material scooping. Driving from place to place, warnings of rocks and walls, and aiming the turret are in the mod already, see [Driving an SRV](REFERENCE.md#driving-an-srv).
8. **Powerplay and GalNet:**
   - Powerplay 2.0 screens and the GalNet news reader in the game.
9. **Long Trips:**
   - Boosting the Frame Shift Drive at neutron stars, for example on the way to Colonia.
10. **Later Careers:**
    - Passengers, evacuations, Squadrons, Fleet Carriers, and building up a star system. The first step is to check how well their screens read.
11. **Core Mining and Thargoids:**
    - Blasting rocks open for their core, and combat against Thargoid ships.

Exobiology waits for on-foot gameplay. The Nomad finds plants from the air, but you have to get out to take the samples.

---

## 5. Long-Term Improvements

1. **Faster Patch-Day Updates:** Quicker turnaround and clearer spoken status whenever a new Frontier game update temporarily pauses menu reading or 3D cues.
2. **More Audio Customization:** Easier ways to customize combat sound packs, beacon tones, and volume balances.
3. **Additional Languages:** Community translations for mod announcements beyond English and Korean.
