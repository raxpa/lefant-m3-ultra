#!/bin/bash
# Avvia l'emulatore Android "lefant" con immagine Google APIs (userdebug → adb root ok).
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export ANDROID_SDK_ROOT="$ROOT/android/sdk"
export ANDROID_AVD_HOME="$ROOT/android/avd"
exec "$ROOT/android/sdk/emulator/emulator" \
    -avd lefant \
    -writable-system \
    -no-snapshot-save \
    -netdelay none -netspeed full \
    "$@"
