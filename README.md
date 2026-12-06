# Lefant — local control from a Mac

🇮🇹 [Versione italiana](README.it.md)

Python CLI to control a Lefant robot vacuum (tested target: **M3 Ultra**)
directly over the local network — no cloud in the loop — using the Tuya
protocol (the Lefant app is a Tuya OEM app; the robot speaks Tuya on TCP
port 6668).

Commands go straight to the robot over Wi-Fi. The cloud is needed **only
once**, to obtain the `local_key`.

## Requirements

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Two dependencies: **`tinytuya`** — the core, used by every CLI command to
talk Tuya over LAN. **`frida`** — optional, needed **only** by
`lefant extract` (reading the local_key from the app in the Android
emulator). If you already have the key, `pip install tinytuya` alone is
enough.

Handy alias: `alias lefant="python3 ~/Documents/GitHub/Lefant/lefant.py"`

## Step 1 — find the robot on the network

```bash
python3 lefant.py scan
```

Shows `device_id` (gwId), IP and Tuya protocol version of every Tuya
device on the LAN. **No local key needed.**

## Step 2 — get the local key

The robot is bound to the Lefant app: the key is not reachable through a
regular Tuya IoT project, and the Lefant app does **not** expose a QR
scanner for "Link App Account". The method used here — **verified on the
M3 Ultra** — extracts the key from the app itself without unbinding the
robot.

### Extracting from the Lefant app via Android emulator + Frida, step by step

The robot **stays bound to the Lefant app**: we install the same app in an
Android emulator on the Mac, log in with our account, and read the key
from the app's memory with Frida. Full walkthrough also in
[`docs/reverse-engineering-method.md`](docs/reverse-engineering-method.md).

**1. Toolchain** (only `sdkmanager` needed, not Android Studio):

```bash
brew install --cask android-commandlinetools
brew install openjdk
```

**2. Local SDK inside the project** (~2 GB, gitignored):

```bash
mkdir -p android/sdk/cmdline-tools
cp -R "$(brew --prefix)/share/android-commandlinetools/cmdline-tools/latest" \
      android/sdk/cmdline-tools/latest
export ANDROID_SDK_ROOT="$PWD/android/sdk"

"$ANDROID_SDK_ROOT/cmdline-tools/latest/bin/sdkmanager" \
    "platform-tools" "emulator" \
    "system-images;android-34;google_apis;arm64-v8a" \
    "platforms;android-34"
```

- `google_apis`, **not** `playstore`: `adb root` is required, impossible
  on Play Store images.
- `arm64-v8a` = native on Apple Silicon; on Intel Macs use `x86_64`.

**3. Create and boot the emulator:**

```bash
"$ANDROID_SDK_ROOT/cmdline-tools/latest/bin/avdmanager" \
    create avd -n lefant -d "pixel_6" \
    -k "system-images;android-34;google_apis;arm64-v8a"

./tools/emulator.sh &                 # the Android window opens
android/sdk/platform-tools/adb wait-for-device
android/sdk/platform-tools/adb root   # userdebug → ok
```

**4. Install the official app.** The APK comes from the official source
(the QR in the robot's manual points to `mobile.useerobot.com`;
alternatively pull the APK of the app already installed on a real Android
phone via `adb pull`):

```bash
android/sdk/platform-tools/adb install lefant.apk
```

**5. Inside the emulator**: open Lefant → **log in with the same account**
as your phone → open the robot page (device data must be loaded in
memory).

**6. Extract the key:**

```bash
python3 lefant.py extract
```

The extractor installs and starts `frida-server` on the emulator, attaches
the app (`com.yunshi.robotlife`), enumerates the device beans in memory
(`DeviceBean`/`DeviceRespBean`) and saves `device_id` + `local_key` + IP
into `~/.config/lefant/config.json`. Done: `python3 lefant.py status`
talks to the robot right away.

Known issues and fixes (app frozen after dirty detach, `script.load`
timeouts, etc.): see
[`docs/reverse-engineering-method.md`](docs/reverse-engineering-method.md) §5.

**7. (Bonus) Sniff new app commands.** With the app open in the emulator:

```bash
python3 tools/sniff_dps.py          # hooks publishDps/sendCommand
# then press a button in the app → prints the exact DP payload
```

That's how room selection (`0x14` frame on dp15) and the station commands
(dp158) were discovered: captured payloads replay identically over LAN
with `lefant raw <dp> <value>`. For commands that are visible in the open,
`lefant monitor --all` in a terminal while pressing buttons in the app is
enough.

Inspired by [hectorzin/Lefant-Home-Assistant-LocalTuya](https://github.com/hectorzin/Lefant-Home-Assistant-LocalTuya)
(validated on M210 Pro Omni; the M3 Ultra is not in the tested list but the
`DeviceBean` mechanism is generic).

### Manual config

If you already have the data from another source:

```bash
python3 lefant.py config --set device_id=XXX local_key=YYY ip=192.168.1.ZZ version=3.3
```

## Usage

```bash
lefant status          # state, battery, known DPs
lefant dps             # full JSON dump of all datapoints
lefant monitor [--all] # live DP watch (--all = also value rewrites)
lefant start           # start cleaning (dp1+dp2)
lefant pause / stop    # pause (dp2=false)
lefant dock            # return to base (dp3=true)
lefant mode fastmapping         # quick mapping run
lefant fan strong      # suction: closed|gentle|normal|strong|superStrong
lefant water middle    # water: closed|low|middle|high
lefant locate          # robot beeps (dp13)
lefant clean-rooms cucina            # room cleaning (names or numeric ids)
lefant clean-rooms soggiorno camera  # multiple rooms
lefant clean-rooms cucina --passes 2 # same room, 2 passes
lefant station empty   # empty dust bin (dp158 sub=01)
lefant station wash    # wash mops (dp158 sub=02)
lefant station stop    # stop station task (dp158 sub=05)
lefant raw 9 strong    # send an arbitrary DP (for experimenting)
lefant config          # show config (key masked)
```

## Verified DP map — M3 Ultra (fw v1.11.177)

| DP | Meaning | Notes |
|----|---------|-------|
| 1  | switch_go | rw bool — start: `1=true; 2=true` |
| 2  | pause/resume (power_go) | wo — `false`=pause, `true`=resume |
| 3  | switch_charge (dock) | wo — `true`=return to dock |
| 4  | mode | rw enum: smart, zone, pose, fastmapping, CleanModeSectorbased, chargego |
| 5  | status | ro enum: standby, smart, paused, goto_charge, charging, wash_mop, drying, dust_collection, relocating, fastmaping... |
| 6  | clean_time | ro minutes of last/current clean |
| 7  | clean_area | ro m² |
| 8  | battery | ro % |
| 9  | suction | rw enum: closed, gentle, normal, strong, superStrong |
| 10 | cistern (water) | rw enum: closed, low, middle, high |
| 13 | seek? | unconfirmed (beep) |
| 15 | command_trans | room selection: `0x14` frame (Frida-captured) |
| 101-103, 120, 150-160 | AA-frame channels | laser-protocol command/report channels |
| 150 | personalized_cleaning | room-list reports; room names on dp183 |
| 158 | station commands | `AA 00 02 00 <sub> <ck>`: 01=empty, 02=wash, 05=stop |
| 182 | map data | binary, non-AA |
| 125 | is_charging | ro bool |
| 27, 45, 110, 122, 162, 165, 171-174 | unidentified | |

Full publishable DP-map documentation:
[`docs/lefant-m3-ultra-dps.md`](docs/lefant-m3-ultra-dps.md).
How it was obtained (method reproducible on other Tuya OEM robots):
[`docs/reverse-engineering-method.md`](docs/reverse-engineering-method.md).

Reference schema (M210 Pro Omni family): `docs/dp_schema_m210_pro_omni.json`.

To discover the real DPs of your own robot:

1. `lefant dps` — see which DPs actually exist.
2. `lefant monitor` in a terminal, then press a command in the Lefant app
   (start, pause, suction change...) and watch which DPs change.
3. If a command uses a different DP than the defaults, fix it:

   ```bash
   lefant config --set dps.suction=104
   ```

4. `lefant raw <dp> <value>` to send test commands.

Room ids are map-specific: the `id → name` mapping is reported on **dp183**
at every map save (watch it with `lefant monitor --all` while renaming a
room in the app). Selection uses the frame
`AA len 14 <passes> <n_rooms> <ids...> <cksum>` on **dp15**, preceded by
`dp2=true` + `dp1=false` and followed by `dp4=CleanModeSectorbased` — the
same sequence `clean-rooms` sends automatically.

## Home Assistant

Verified on HAOS via **shell_command** — full guide in
[`docs/home-assistant.md`](docs/home-assistant.md), config example in
[`homeassistant/lefant.yaml`](homeassistant/lefant.yaml).

Copy `lefant.py` + `config.json` + the vendored `tinytuya` package into
`/config/lefant/` and every CLI command becomes an HA action
(`shell_command.lefant_*`), plus battery/state sensors via `command_line`.

A deliberate choice over generic Tuya integrations: the Lefant app stays
fully functional and the station commands (empty dust bin, wash mops)
work — they are not covered by standard profiles.

## Notes and limits

- 2.4 GHz Wi-Fi only during pairing; LAN control works on any network.
- Only one local "channel" at a time: if the Lefant app is locally
  connected to the robot, some CLI commands may need a retry.
- The local key changes on every re-pairing of the robot.
- `config.json` and `devices.json` are git-ignored: they contain the key.

## Security and privacy

- Local Keys authenticate local device communication. Keep them private.
- Never publish `devices.json` or commit Local Keys.
- Avoid publishing private Device IDs unnecessarily.
- This project only targets an Android environment controlled by the user.
- You sign in to Lefant manually; the project does not collect or transmit credentials.

## Legal and disclaimer

This is an unofficial community project. It is not affiliated with Lefant, Tuya, ThingClips, or Home Assistant. Lefant, Tuya, ThingClips, and Home Assistant are trademarks of their respective owners.

The project is intended for interoperability with devices owned by the user. No Lefant APKs, `frida-server` binaries, or other proprietary binaries are distributed.
