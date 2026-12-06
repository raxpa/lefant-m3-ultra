# How the Lefant M3 Ultra was reverse-engineered (method)

🇮🇹 [Versione italiana](reverse-engineering-method.it.md)

Reproducible methodology used to obtain local control of a Tuya OEM robot
vacuum **without unbinding it from the vendor app**. Works for other Lefant
models and other Tuya OEM apps. No personal data required beyond your own
account credentials.

The whole workflow was done **on macOS (Apple Silicon)** — every step below
includes the concrete Mac commands. An Intel Mac works too: just pick the
`x86_64` system image instead of `arm64-v8a` (it will run under emulation,
slower but functional).

## 1. Identify the device on the LAN

Tuya devices broadcast their `gwId` (= device_id) and protocol version over
UDP. One scan finds IP + id + protocol version:

```bash
pip install tinytuya
python3 -c "import tinytuya; print(tinytuya.deviceScan())"
```

The vacuum answered with protocol **3.3** — the simplest flavour (no
3.4/3.5 session-key negotiation). The `gwId` is also shown in the vendor
app as "serial number" in the device info page, so no sniffing is needed.

## 2. Extract the `local_key` — Android emulator + Frida on macOS

The local key is not visible in the app and not obtainable from a Tuya IoT
project while the device stays bound to the OEM app. The trick: run the
app itself inside an emulator you control, log in with the same account,
and read the key from the app's memory with Frida.

### 2.1 Toolchain (no Android Studio needed, ~2 GB)

```bash
brew install --cask android-commandlinetools   # sdkmanager + avdmanager
brew install openjdk                           # sdkmanager needs Java
```

Create a project-local SDK and install the components:

```bash
mkdir -p android/sdk/cmdline-tools
# sdkmanager insists on the <sdk>/cmdline-tools/latest layout:
cp -R "$(brew --prefix)/share/android-commandlinetools/cmdline-tools/latest" \
      android/sdk/cmdline-tools/latest

export ANDROID_SDK_ROOT="$PWD/android/sdk"
SDKM="$ANDROID_SDK_ROOT/cmdline-tools/latest/bin/sdkmanager"

"$SDKM" "platform-tools" "emulator" \
        "system-images;android-34;google_apis;arm64-v8a" \
        "platforms;android-34"
```

Key choices:

- **`google_apis`, NOT `playstore`**: Play Store images are production
  builds where `adb root` is refused. Google APIs images are userdebug →
  `adb root` works, which is required to run frida-server.
- **`arm64-v8a` on Apple Silicon**: the image runs natively (fast). On
  Intel use `x86_64`.
- `platforms;android-34` looks redundant but `avdmanager` refuses to create
  an AVD without it.

### 2.2 Create and boot the AVD

```bash
"$ANDROID_SDK_ROOT/cmdline-tools/latest/bin/avdmanager" \
    create avd -n lefant -d "pixel_6" \
    -k "system-images;android-34;google_apis;arm64-v8a"

"$ANDROID_SDK_ROOT/emulator/emulator" -avd lefant -writable-system \
    -no-snapshot-save -netdelay none -netspeed full &
adb wait-for-device
adb root          # userdebug image → OK
```

### 2.3 Install the vendor app and frida-server

Get the **official APK** — the manual's QR code for the app pointed to the
vendor's download endpoint (`mobile.useerobot.com`), safer than mirrors:

```bash
adb install lefant.apk
```

frida-server must match the Frida Python version and the device ABI:

```bash
pip install frida          # note the version, e.g. 17.31.x
curl -L -o fs.xz "https://github.com/frida/frida/releases/download/<ver>/frida-server-<ver>-android-arm64.xz"
xz -d fs.xz && mv fs frida-server
adb root
adb push frida-server /data/local/tmp/
adb shell "chmod 755 /data/local/tmp/frida-server"
adb shell "setsid /data/local/tmp/frida-server >/dev/null 2>&1 < /dev/null &"
```

### 2.4 Log in, then read the beans

Log in inside the emulator with the **same account** as the phone app —
the robot stays bound and keeps working everywhere. Open the device list /
robot page so the device objects are loaded in memory.

The Frida agent enumerates device bean objects in the app heap:
`com.thingclips.smart.sdk.bean.DeviceBean` on older SDK versions,
`DeviceRespBean` on ours — dump `devId`, `localKey`, `mac`, `productId`
from every instance (see `tools/devicebean_agent.ts`).

For TypeScript agents, `frida.Compiler` needs `frida-java-bridge` locally:

```bash
cd tools && npm install frida-java-bridge
```

(If `npm install` fails with `EBADF`, downloading the package tarball from
registry.npmjs.org and unpacking it into `tools/node_modules/` works.)

## 3. Map the datapoints — passive DP monitor

`tinytuya` holds a persistent connection to TCP 6668. While it listens,
press buttons in the vendor app (emulator or phone — same result) and diff
the reported DPs:

```bash
lefant monitor --all
```

Two critical details:

- **`--all`, not just diffs.** Several commands re-write a DP with its
  *current* value — invisible in a pure diff.
- **Some DPs are write-only** (`dp2`/`dp3` never appear in reports), so
  absence from the report stream doesn't mean absence of the DP.

This alone revealed: start/pause/resume/dock, modes, fan/water enums,
battery/time/area, fault, all `dp5` status values, and the AA-frame
channels.

> Only **one** local Tuya connection is accepted at a time — close the
> monitor before sending test commands.

## 4. Capture cloud-only commands — Frida `publishDps` hook

Room selection and the dock/station commands produced **no observable LAN
traffic** — the app sends them over its cloud channel. The solution was to
hook the app's own command path (`tools/hook_publish.ts` +
`tools/sniff_dps.py`):

- Hook every `publishDps*`/`sendCommand`/`sendDps*` overload in
  `com.thingclips.*` / `com.yunshi.*` classes.
- Enumerate class **names** first and `Java.use()` only the few hundred
  plausible ones — `Java.use` on every loaded class takes minutes.
- Every call prints the exact DP JSON the app publishes, e.g.
  `{"15": "qgAEFAEBBhw="}` → base64-decode → `AA 00 04 14 01 01 06 1C`.

Replaying the captured payloads on the LAN DP channel (`set_value`)
reproduces the behaviour 1:1 — the robot accepts the same writes locally.

## 5. Practical gotchas (all hit on macOS)

- A **dirty Frida detach** (client killed, load timeout) leaves the app
  frozen — subsequent attaches time out at `script.load()`. Fix:
  `adb shell am force-stop <pkg>` + relaunch, then attach **once** with a
  clean session. If it still fails, restart the emulator and frida-server.
- Defer heavy agent work with `setTimeout` so `script.load()` returns
  before the Java VM thread runs your hooks — otherwise load() itself
  times out while the VM thread is busy.
- `Java.perform` requires `frida-java-bridge`; a plain JS script gets a
  `ReferenceError: 'Java' is not defined`. Compile TS agents with
  `frida.Compiler`, or bundle the bridge.
- `pidof <pkg>` changes after every force-stop — always re-read it.
- Dedup matters twice: the robot ignores a write identical to the last
  known value, and a naive monitor hides it.
- Report frames ≠ command frames: both live on the same DP, but only the
  command form (`AA 00 02 …`) is accepted.
- The app may freeze at login or randomly while instrumented — restarting
  the emulator (not just the app) cleared it every time.
