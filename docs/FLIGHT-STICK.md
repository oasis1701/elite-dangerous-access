# Flight stick setup, for an AI assistant

This page is for an AI assistant that sets up a flight stick for a player who uses NVDA. The player's part is in the [tutorial](../tutorial.md#use-a-flight-stick). You measure the stick together with the player and then write its axes and buttons into the game's bindings file.

The steps were worked out with one VKB Gladiator EVO, and that player flies with the result. The directions below also match the presets that the game ships for other sticks. Separate throttles and pedals have not been tried.

## Before you start

1. Ask which stick, throttle and pedals the player has, and whether they are plugged in.
2. The player has to apply the keyboard preset first, on the **Mod** tab of the mod's launcher. The stick is added to that file.
3. The game must be closed while you change the file. Ask the player to exit it, and check that `EliteDangerous64.exe` is not running.
4. The file is `%LOCALAPPDATA%\Frontier Developments\Elite Dangerous\Options\Bindings\EliteAccessKeyboard.4.2.binds`. Copy it in the same folder first, under a name ending in `.bak`, and tell the player what the copy is called.

## Find the device name

The game names a device in one of two ways.

- Known devices have a name in `ControlSchemes\DeviceMappings.xml` in the game's folder, next to `EliteDangerous64.exe`. Look for the device's VID and PID there. A Thrustmaster T.16000M is `T16000M`, for example.
- Any other device is named by its VID followed by its PID, as eight hexadecimal digits. The VKB stick with VID 231D and PID 0201 is `231D0201`.

`WindowsDevices` in `src/elite_access/stick_input.py` lists the connected sticks with their VID and PID and reads the positions of their axes. It uses only Python's standard library. It does not return the buttons. Read those with `joyGetPosEx` from `winmm`, where the lowest bit of `dwButtons` is button 1.

## Measure the axes

Never guess an axis or its direction, because sticks differ. On the VKB stick the twist runs the other way than on most sticks.

1. Ask for one movement at a time. Say both the movement and what it does in the ship, because tilting and twisting are easy to mix up.
2. Tell the player how you will signal the start and the end. A short script can beep with `winsound.Beep`, so that nobody has to read the screen while holding the stick.
3. Ask the player to move everything once, including the lever. Until then Windows can report every axis as centered. Then read the resting position. During each movement, record which axis changes the most, and whether its value rises or falls.
4. Do every movement twice. If the two results differ, measure again.

| Movement | In the ship | Setting in the file |
| --- | --- | --- |
| Pull the stick back and hold it | nose up | `PitchAxisRaw` |
| Tilt the stick to the right and hold it | roll right | `RollAxisRaw` |
| Twist the stick to the right and hold it | nose turns right | `YawAxisRaw` |
| Push the throttle lever all the way forward | more speed | `ThrottleAxis` |

Windows and the game use different names for the axes.

| Windows | Game |
| --- | --- |
| X | `Joy_XAxis` |
| Y | `Joy_YAxis` |
| Z | `Joy_ZAxis` |
| R | `Joy_RZAxis` |
| U | `Joy_RXAxis`, not tried |
| V | `Joy_RYAxis`, not tried |

## Set the direction

`Inverted` depends on whether the value rose or fell during the movement in the table.

| Setting | Value rises | Value falls |
| --- | --- | --- |
| `PitchAxisRaw`, stick pulled back | `1` | `0` |
| `RollAxisRaw`, stick tilted right | `0` | `1` |
| `YawAxisRaw`, stick twisted right | `0` | `1` |
| `ThrottleAxis`, lever pushed forward | `0` | `1` |

An axis entry looks like this:

```xml
<PitchAxisRaw>
	<Binding Device="231D0201" Key="Joy_YAxis" />
	<Inverted Value="1" />
	<Deadzone Value="0.00000000" />
</PitchAxisRaw>
```

For a lever that stays where it is put, set `<ThrottleRange Value="Bindings_ThrottleForewardOnly" />`, with the game's own spelling. Pulled all the way back, the lever then means zero, and the player goes backwards with the `S` key.

## Set the fire buttons

Put at least primary fire on the stick. The keyboard key for it is `Space`, and holding `Space` silences NVDA.

Ask the player to press the button they want, and read its number. Button 1 is `Joy_1`. Some triggers press one button halfway and a second one all the way, so ask for both. Keep the keyboard key in `Primary` and put the stick in `Secondary`:

```xml
<PrimaryFire>
	<Primary Device="Keyboard" Key="Key_Space" />
	<Secondary Device="231D0201" Key="Joy_1" />
</PrimaryFire>
```

`SecondaryFire` works in the same way.

## Write and check the file

1. Change only the entries that you measured. Leave the keyboard keys and everything else as they are, and keep the file's encoding.
2. Parse the file as XML afterwards, and compare it with the backup. Only the intended entries may differ.
3. Tell the player to plug the stick in before starting the game. The game may refuse a bindings file that names a missing device.
4. Let the player do the test flight in the tutorial. If a direction is wrong, close the game and change `Inverted` for that axis only.

The game must be closed again for every later change. If anything goes wrong, copy the backup over the file. Applying the keyboard preset again keeps the stick's settings.
