# Sim Cruise Control

A small cruise control app for driving games on Windows. It holds your speed on long
free roam drives.

It reads speed and pedals from the shared memory that the game offers to other apps (read
only), and presses the game's throttle key in short pulses to hold the speed. It can also slow
down by tapping the brake key in the same way. It does not change game files or game memory.

It also shows a small transparent display over the game:

![The overlay in five states: on, pedal, braking, paused and off](docs/overlay.png)

## Supported games

| Game | State |
| --- | --- |
| Assetto Corsa EVO | Tested by the author |
| Assetto Corsa (the first one) | Included, but **not tested** |
| Other games | Only if you add them in `games.json`, **not tested** |

- The app finds the running game by itself and shows its name. Games that nobody has tested
  are marked "(untested)".
- It presses the key only while the window of that game is in front.
- In Assetto Corsa the app cannot see the handbrake, so the handbrake does not turn it off.
  It also takes the clutch position at the moment you start cruise control as "not pressed".
- Racing-only games are left out on purpose. Please do not add them.

## Fair play and online use

- This is an unofficial tool. No game developer has approved it.
- **Nobody can promise that you will not be banned for using it.** You use it at your own risk.
- Check the rules of the game and of the server before you use it online. If you are not
  sure, ask the server admin or leave it off.
- Do not use it in races, time attacks or ranked events.
- It is only for games. Never use it with a real vehicle.

The app shows these points at the first start, and you must accept them once.

## Download and first start

You need Windows 10 or 11 (64-bit). You do not need Python or administrator rights.

1. Download `Sim-Cruise-Control.exe` from the **Releases** page of this project on GitHub. This one
   file is the whole app, there is no installer.
2. Put it into its own folder, for example in Documents. The app saves its settings next to the
   .exe, so do not use `Program Files`.
3. Start it, read the notice and accept it. Then follow the
   [setup for Assetto Corsa EVO](#setup-in-assetto-corsa-evo).

To remove the app, close it and delete the folder.

### The Windows warning

Windows may say that the app is from an **unknown publisher**. This is because the app is not
signed. A signing certificate costs money, and this is a free hobby project. The warning does not
mean that Windows found something bad, but it also does not mean that the app is safe. So decide
yourself if you trust it. You can:

- **Check where the file comes from.** The .exe on the Releases page is built by GitHub from the
  public source code, not on somebody's PC. With the [GitHub CLI](https://cli.github.com/) you can
  check this. Replace `OWNER/REPOSITORY` with the two names in the address of this GitHub page:

  ```powershell
  gh attestation verify .\Sim-Cruise-Control.exe --repo OWNER/REPOSITORY
  ```

  This shows which source code and which build made the file. It does not check if the code is good.
- **Check that the download is complete.** Compare this with the line in `SHA256SUMS.txt` from the
  same page. Capital and small letters do not matter:

  ```powershell
  Get-FileHash .\Sim-Cruise-Control.exe -Algorithm SHA256
  ```

- **Do not use the .exe at all.** Read the code and [run it from source](#run-from-source).

If you decide to trust it, choose **More info** and then **Run anyway**. If **Smart App Control** is
on in Windows 11, Windows may block the app without this choice. Then only running from source is
left. Do not turn off protection of Windows for this app.

### Good to know about the single file

- The .exe contains Python and everything else that the app needs. At each start it unpacks itself
  into a temporary folder of Windows, and deletes that folder when you close it. So it starts a
  little slower than other small apps.
- Some antivirus programs do not like files that unpack themselves, and may report the app by
  mistake. If that happens, do not just ignore it. Check the file as described above, or run the app
  from source.

### Update to a new version

1. Close the app.
2. Replace `Sim-Cruise-Control.exe` with the new one. Keep `cruise_config.json`, and `games.json` if
   you have one, in the same folder. Your settings stay.

The title of the window shows the version.

## Setup in Assetto Corsa EVO

The game has two inputs each for the throttle and the brake: an **axis** input for pedals, and a
separate **non-axis** input for a key or button. The app uses the second one, so your pedals stay as
they are.

1. In the control settings of the game, keep your throttle and brake pedals on the **axis** inputs.
2. Bind the separate **non-axis** throttle input to the `W` key, and the **non-axis** brake input to
   the `S` key.
3. Start Sim Cruise Control. In the **Controls** tab, click **Change** next to
   **My throttle pedal**. Start with your foot off, press the pedal fully, then release it.
   You have 5 seconds. Do not move the wheel or other pedals.
4. Do the same for **My brake pedal**. Press it as firmly as in normal driving, because many brake
   pedals measure force.
5. If you want other buttons, set them in the same tab. Keys and buttons of USB devices both work.
6. Drive at 25 km/h or more in a forward gear and press the on/off button (`F6` at first). Try it on
   an empty road first.

If you want other keys than `W` and `S`, set the same keys in the **Advanced** tab. If the game does
not notice a key while you bind it, click **Throttle** or **Brake** next to **Press it for the game
in 5 s** in that tab and switch to the game. The app then holds the key for 1.5 seconds.

### Slow down with the brakes

This is on at first, and the author tested it in Assetto Corsa EVO. The app taps the brake key when
the car is too fast.

- It needs both pedals from steps 3 and 4. The brake value of the game then also contains the braking
  of the app, so only your real pedal shows when **you** brake. With the throttle pedal, the app
  never brakes while you press the throttle.
- If one of them is not set or not connected, the app never presses the brake key, and the window
  says so. Everything else works, and the brake in the game still turns cruise control off.
- If you do not want it, turn off **Slow down with the brakes** in the **Behaviour** tab. Then you do
  not need the `S` key.

## How it behaves

**It turns off when:**

- you press the off button, the brake or the handbrake
- you select reverse, or the speed falls more than 8 km/h below the lowest speed
- the car stops suddenly, for example in a crash
- the game is closed, or you leave the drive, for example to the main menu or a replay
- the clutch is pressed or the car is in neutral for more than 4 seconds
- the car stays more than 20 km/h too slow for 3 seconds (try a lower gear)
- you choose **Turn cruise control off** for the clutch or the throttle, and press it

**It pauses and then continues when:**

- you press the clutch or go through neutral to change gear
- you press your throttle pedal to go faster. Release the pedal to return to the set speed.
  This needs **My throttle pedal** to be set.
- you pause the game, switch to another window, or the game sends no data for a moment

**While the game is paused or another window is in front,** the app releases its keys and
ignores your buttons and pedals. So nothing turns cruise control off or changes the speed. When you
are back, it waits about a third of a second and then continues with the same set speed. If you hold
the brake, the handbrake or the clutch at that moment, it does what it always does. If the car is
too slow or in reverse, cruise control turns off.

Online, the game does not stop when you switch windows. The car then rolls on without throttle from
cruise control, and nobody steers. That stays your job.

**With "Slow down with the brakes" turned on:**

- The car first slows down by itself. The app brakes when the car is more than 2 km/h too fast, for
  example downhill, after you set a lower speed, or when you release the throttle after overtaking.
- It slows down step by step, by about 15 km/h per second, and not suddenly. For gentler braking,
  make **Slowing down** lower.
- Downhill, it holds the speed about 1 to 2 km/h above the set speed.
- Your real brake pedal turns cruise control off at once, and both keys are released.
- It does not brake while you press the throttle or the clutch, in neutral, during a pause, or below
  the lowest speed.
- **It is not an emergency brake.** It does not see traffic, walls or corners, and it does not stop
  the car. You must brake yourself.

**Good to know:**

- Without that option, or without both pedals, it never brakes. Downhill the car can then go over the
  set speed.
- It presses real keys. If you leave it on and open the game chat, it types `w`, or `s` while it
  brakes. Turn it off first. The same can happen in a menu of the game if the game does not report
  a pause.

## Overlay

The overlay is a small display without a border that stays on top of the game. At first, it is shown
at the bottom centre of the main monitor while a game is in front, and its position is locked. Click
**Attach display** in the main window to hide it, and **Detach display** to show it again.

| It shows | Meaning |
| --- | --- |
| Large number | The set speed. Dimmed = the last set speed, while cruise control is off |
| Small number | Your speed now |
| **ON**, green | Cruise control holds the speed |
| **PEDAL**, blue | You press your throttle pedal more than cruise control does |
| **BRAKING**, red | Cruise control uses the brakes |
| **PAUSED**, amber | The clutch is pressed, the car is in neutral, the game is paused, or another window is in front |
| **OFF**, grey | Cruise control is off. The reason is shown for 3 seconds |

**To move it:** hold `Ctrl` + `Shift` and drag it with the left mouse button from anywhere on it. It
snaps to the edges and to the centre of the screen. Turn the mouse wheel over it to change its size.
A thin frame shows that it can be moved.

While it is locked, mouse clicks go to the game. If you turn off **Lock position**, you can drag it
without the keys.

Without the lock, the overlay is always visible, also when no game is in front.

**Good to know:**

- Run the game in **borderless window** mode. The overlay cannot appear over exclusive full screen.
- It is not visible inside VR headsets.
- It is a normal Windows window. It does not change the game or put anything into it.
- It needs Windows 10 or newer. The mouse wheel needs the Windows setting "Scroll inactive
  windows when hovering over them", which is on by default.
- If your game uses `Ctrl` + `Shift` for something, the game still gets these keys too.

## Settings

Changes are saved at once. The values in brackets are the ones at first.

**Controls**

| Setting | Meaning |
| --- | --- |
| On at current speed / off | Starts and stops cruise control. At first `F6` |
| Faster, Slower | Next speed step up or down. Hold to repeat. At first `F8` and `F7` |
| Resume last speed | Starts again with the last set speed. At first `F5` |
| My throttle pedal | Your real pedal, so that it can take over |
| My brake pedal | Your real pedal. Needed for **Slow down with the brakes**. Without that option, the brake comes from the game |

To set a pedal, click **Change**, start with your foot off, press it and release it. You have
5 seconds. The window then shows how far the pedal is pressed. **Clear** removes a pedal. Everything
else, such as the clutch and the handbrake, comes from the game.

**Behaviour**

| Setting | Meaning |
| --- | --- |
| Speed step (5 km/h) | Faster and Slower go to the next multiple of this |
| Lowest speed (25), Highest speed (300) | Limits for the set speed. It turns off 8 km/h below the lowest speed |
| Speeding up (7 km/h per second) | How quickly it goes to a higher set speed. Lower is gentler |
| When I press the throttle | Speed up and then continue (at first), or turn off |
| When I press the clutch | Pause and then continue (at first), or turn off. Neutral always pauses |
| Most throttle it may use (80 %) | Lower is gentler, but the car may get slower uphill |
| Slow down with the brakes (on) | See [above](#slow-down-with-the-brakes) |
| Start braking above target by (2 km/h) | Below this, the car only rolls. If the car often changes between throttle and brake on a flat road, make it higher. With 1 this can happen in many cars |
| Slowing down (15 km/h per second) | How quickly it goes to a lower speed. Higher brakes harder |
| Most brake it may use (50 %) | Higher can hold steeper hills. Make it lower if the wheels lock in a car without ABS |
| Play sounds (off) | Short tones for on, off, speed steps, and when cruise control pauses and continues |

**Overlay**

| Setting | Meaning |
| --- | --- |
| Show overlay (on) | The same as **Detach display** |
| Lock position (on) | Mouse clicks go to the game. Hold `Ctrl` + `Shift` to move it |
| Only while a game is in front (on) | Hides it when you use other programs |
| Size (100 %) | 50 to 250 percent |
| Dark background (0 %) | 0 is fully transparent, 100 is solid |
| Reset position | Puts it at the bottom centre of the main monitor |

**Advanced**

The throttle and the brake have separate fine tuning. The brake values are visible only with **Slow
down with the brakes**.

| Setting | Meaning |
| --- | --- |
| Send throttle with | Keyboard key, or vJoy pedal (see below) |
| Throttle key, Brake key in the game | The keys that you set in the game. They must be different |
| Press it for the game in 5 s | Holds the key for 1.5 seconds, to bind it in the game |
| Reaction strength (0.08) | Higher holds the speed more tightly, but the throttle moves more |
| Slow correction (0.03) | Helps to hold the speed on hills. Too high makes the speed swing |
| Key pulse length (120 ms) | One press and release of the throttle key. Shorter is smoother, but a game may miss very short presses |
| Brake that turns it off (3 %) | How far you press the brake. Make it higher for a noisy pedal |
| Brakes: Brake strength (0.08) | Higher brakes harder when the car is too fast. Too high feels jerky |
| Brakes: Slow correction (0.02) | Helps to hold the speed downhill. Too high makes the speed swing |
| Brakes: Key pulse length (120 ms) | The same as above, but for the brake key |
| Reset to defaults | Only for the values under **Fine tuning** and **Fine tuning: brakes**. Click it twice |
| Write cruise_log.csv (off) | Saves driving data next to the app while cruise control is on |
| Find devices again | Use it after you connect a USB device |
| Licences | The licences of this app and of the parts in it |

## vJoy, if a game does not accept key and pedal together

Some games may ignore a key while you use pedals. Then you can try
[vJoy](https://github.com/jshafer817/vJoy), a separate driver that adds a virtual game
controller:

1. Install vJoy in its normal folder and enable device 1 with an X axis.
2. Set **My throttle pedal** in the app, then choose **vJoy pedal** in the Advanced tab.
3. Bind the throttle axis in the game to the vJoy X axis. The app now passes your real pedal
   on, so it must run whenever you drive.

vJoy is only for the throttle. **Slow down with the brakes** still presses the brake key, so it works
only if the game accepts that key together with your pedals.

Use vJoy only if you need it. In January 2025 one Assetto Corsa EVO player reported lost
force feedback with vJoy devices. The vJoy way is not tested.

## Troubleshooting

- **The throttle or the brake stays pressed:** the app releases the keys when it closes. If Windows
  stopped it by force, tap `W` and `S` once.
- **It brakes too little or too late:** make **Most brake it may use** or **Brake strength** higher.
  If the game smooths the keys a lot, short presses have little effect.
- **It says "Waiting for a game":** drive on the track first. In menus the game may send no data.
- **It finds data, but the game window "was not in front yet":** click into the game. If the
  text stays after that, your game is not supported.
- **Nothing happens, or Windows refused the key press:** the game may run as administrator.
  Start the game without administrator rights. If that is not possible, start this app as
  administrator too.
- **It turns off with "brake" but you did not brake:** the brake pedal is noisy. Make
  **Brake that turns it off** higher.
- **A button of my button box does not work:** only buttons 1 to 32 of each device are
  supported. Some devices also have more axes than the 6 that the app can read.
- **The pedal does not take over:** set **My throttle pedal** again.
- **It says that settings were wrong or damaged:** the app corrected them. A file that it
  could not read is kept as `cruise_config.broken.json`.
- **The overlay is not visible:** use borderless window mode, and check that a game is in front.
  If it is lost, click **Reset position**.
- **The throttle or the sounds behave strangely:** check that no second copy of the app is running,
  also no old version in a console window.
- **You hear tones although "Play sounds" is off:** look at **Last sound of this app** in the
  **Advanced** tab. It shows the last tone, when it was, and why. If the time does not fit, the tone
  came from another program. The app shows a warning if it finds another copy of itself.
- **Start with fresh settings:** close the app and delete `cruise_config.json`.

## Privacy

The app does not use the network and collects nothing. Your settings stay in one file next to
the .exe, `cruise_config.json`. It contains your buttons and the USB ids of your devices, but no
name. `cruise_log.csv` is written only if you turn it on.

## Add a game with games.json

This is for people who know the shared memory layout of their game. It works only for games
that offer named shared memory with a fixed layout.

1. Download [games.example.json](games.example.json) from this repository, save it as `games.json`
   next to the .exe, and change it.
2. Restart the app. If something is wrong, the window says what, and the file is not used.
3. Test it offline first.

The file is a list of games. Each game has:

| Entry | Meaning |
| --- | --- |
| `name` | Shown in the window |
| `exe` | List of the file names of the game |
| `physics`, `graphics` | Names of the shared memory maps. `graphics` can be `null` |
| `fields` | Where each value is: map, byte offset, and `"i"` (int32) or `"f"` (float32) |
| `live` | Value of `status` while you drive. Needed if there is a `status` field |
| `paused` | Not needed. Value of `status` while the game is paused. Any other value then means that the drive has ended |
| `clutch_up` | Clutch value with the pedal up, 0 to 1. Use `null` if you do not know |
| `tested` | `true` removes the "(untested)" mark |

| Field | Needed | Meaning |
| --- | --- | --- |
| `packet_id` | yes | A number that changes while the game runs |
| `speed` | yes | km/h |
| `gear` | yes | 0 = reverse, 1 = neutral, 2 = first gear |
| `brake` | yes | 0 to 1 |
| `gas` | no | 0 to 1. Without it, the start can be less smooth |
| `clutch` | no | 0 to 1. Without it, the clutch does nothing |
| `handbrake` | no | 0 to 1. Without it, the handbrake does not turn cruise control off |
| `status` | no | Tells the app if you drive |

Without `status` or `paused`, the app notices a pause only because another window is in front, the
data stops, or the speed stays exactly the same. This can take about half a second, and the app may
press the throttle key until then. Without `paused`, any `status` other than `live` is a pause.

Offsets must be 0 to 65535 and a multiple of 4. A game in `games.json` is used before a
built-in game with the same `exe`.

## Run from source

You need Windows and Python 3.10 or newer from python.org. In the folder of the project:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -e .
.venv\Scripts\python -m sim_cruise_control
```

From source, the app keeps `cruise_config.json` and `games.json` in the folder where you start
it, not next to the code. The .exe keeps them next to itself.

Run the tests with `.venv\Scripts\python -m unittest discover -s tests`.

## Build the app

You need Python 3.10 (64-bit) from python.org. Run `build.bat`. It creates `.venv`, downloads
PyInstaller in exactly the versions from `tools/requirements-build.txt`, runs the tests, and makes
`dist\Sim-Cruise-Control.exe` and `dist\SHA256SUMS.txt`. If you start the app there, it keeps its
settings in `dist`. The build never changes them.

GitHub runs the same `build.bat` for every push and pull request (`.github/workflows/build.yml`), and
the releases are made there. Your own file may have another SHA256 than the download.

### Make a release

For the maintainer:

1. Change `__version__` in `src/sim_cruise_control/__init__.py`, and write
   `docs/release-notes/VERSION.md`. The build stops without it.
2. Commit everything to `master` and push it. Wait until the build on GitHub is green.
3. Push a tag with the same version, for example `git tag v1.2.4` and `git push origin v1.2.4`.
4. GitHub builds the .exe, signs where it was built, and makes a **draft** release with the .exe,
   `SHA256SUMS.txt` and the release notes. The signing works only when the repository is public, so
   make it public before you push the tag.
5. Download the .exe from the draft, test it in the game, and then publish the draft.

A published release is never changed by the build. For a fix, use a new version.
Do not commit or upload the `dist` folder, because your own settings may be in it.

## Folders

```text
src/sim_cruise_control/
  app.py        the window and the start of the app
  engine.py     the control loop, in its own thread
  control.py    decides the throttle and the brake, and turns them into key pulses
  games.py      game profiles, games.json, and reading the game
  overlay.py    the display over the game
  drawing.py    draws the overlay
  sounds.py     tones for the changes of cruise control
  others.py     finds other running copies
  devices.py    keyboard, vJoy, USB devices and the game window
  config.py     settings, their limits, and repair of damaged files
tests/          unit tests
games.example.json   start point for your own games.json
docs/           the overlay picture and the release notes
build.bat       runs the tests and makes the .exe
tools/          the build script and the exact versions for the build
.github/        builds the app on GitHub
pyproject.toml  package description
```

## Licence

MIT, see [LICENSE](LICENSE). The .exe also contains Python, Tcl/Tk and the start files of
PyInstaller, which have their own licences. The **Licences** button in the **Advanced** tab shows
all of them.

This project is not affiliated with KUNOS Simulazioni or any other game developer. Game names
belong to their owners. It was written with the help of AI.
