# How the Lefant M3 Ultra was reverse-engineered (method)

Reproducible methodology used to obtain local control of a Tuya OEM robot
vacuum **without unbinding it from the vendor app**. Works for other Lefant
models and other Tuya OEM apps. No personal data required beyond your own
account credentials.

## 1. Identify the device on the LAN

Tuya devices broadcast their `gwId` (= device_id) and protocol version over
UDP. `tinytuya.deviceScan()` found the vacuum and showed protocol **3.3** —
the simplest flavour (no 3.4/3.5 session-key negotiation).

## 2. Extract the `local_key` — Android emulator + Frida

The local key is not visible in the app and not obtainable from a Tuya IoT
project while the device stays bound to the OEM app. Instead:

1. Create an AVD with a **"Google APIs"** image (NOT Play Store — those
   are production builds where `adb root` fails). On Apple Silicon pick
   `arm64-v8a` so it runs natively.
2. Install the **official APK** of the vendor app (the manual's QR code
   pointed to the vendor's download endpoint — better than APK mirrors).
3. Push and run `frida-server` (`adb root` works on userdebug images).
4. Log in with the **same account** used on the phone — the robot stays
   bound, nothing is lost.
5. Frida agent enumerates device bean objects in the app heap
   (`com.thingclips.smart.sdk.bean.DeviceBean`, or on this app version
   `DeviceRespBean`) and reads `devId`, `localKey`, `mac`.

Tools: `tools/extract_keys.py`, `tools/devicebean_agent.ts`.

## 3. Map the datapoints — passive DP monitor

`tinytuya` holds a persistent connection to TCP 6668. While it listens,
press buttons in the vendor app and diff the reported DPs.

Two critical details:

- **Monitor value rewrites, not only diffs.** Several commands re-write a
  DP with its *current* value — invisible in a pure diff (`monitor --all`).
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
hook the app's own command path:

- Hook every `publishDps*`/`sendCommand`/`sendDps*` overload in
  `com.thingclips.*` / `com.yunshi.*` classes
  (`tools/hook_publish.ts` + `tools/sniff_dps.py`).
- Enumerate class **names** first, `Java.use()` only the few hundred
  plausible ones — `Java.use` on every Tuya class takes minutes.
- This prints the exact DP JSON the app publishes, e.g.
  `{"15": "qgAEFAEBBhw="}` → decode base64 → `AA 00 04 14 01 01 06 1C`.

Replaying the captured payloads on the LAN DP channel (`set_value`)
reproduces the behaviour 1:1 — the robot accepts the same writes locally.

## 5. Practical gotchas

- A **dirty Frida detach** (kill the client, load timeout) leaves the app
  frozen — subsequent attaches time out. Fix: `am force-stop` + relaunch,
  one clean session.
- Defer heavy agent work (`setTimeout`) so `script.load()` returns before
  the Java VM thread runs your hooks.
- Dedup matters twice: the robot ignores a write identical to the last
  known value, and a naive monitor hides it.
- Report frames ≠ command frames: both live on the same DP, but only the
  command form (`AA 00 02 …`) is accepted.
