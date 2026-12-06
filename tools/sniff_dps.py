#!/usr/bin/env python3
"""Sniffa i comandi DP che l'app Lefant invia al robot (cloud o LAN).

Attacca Frida all'app in esecuzione sull'emulatore e aggancia tutti i
metodi publish*/send* delle classi Tuya/Yunshi. Ogni chiamata viene
stampata live: premendo i pulsanti nell'app si vede il payload esatto.

Uso:  .venv/bin/python tools/sniff_dps.py [--timeout 300]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))

from extract_keys import (  # noqa: E402
    ToolError, build_agent, check_app, ensure_frida_server,
    frida_module, locate_adb, select_serial,
)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--timeout", type=float, default=300, help="secondi di ascolto")
    args = p.parse_args()

    try:
        adb = locate_adb(None)
        serial = select_serial(adb, None)
        pid = check_app(adb, serial)
        ensure_frida_server(adb, serial, None)
        frida = frida_module()
        bundle = build_agent(TOOLS_DIR / "hook_publish.ts")
        device = frida.get_usb_device(timeout=10000)
        session = device.attach(pid)
        script = session.create_script(bundle)

        def on_message(msg, _data):
            if msg.get("type") == "send":
                pl = msg.get("payload", {})
                if pl.get("type") == "info":
                    print(pl.get("msg", ""))
                    sys.stdout.flush()
                elif pl.get("type") == "call":
                    print(f"{time.strftime('%H:%M:%S')}  {pl['m']}")
                    for i, a in enumerate(pl.get("args", [])):
                        print(f"           arg{i}: {a}")
                    sys.stdout.flush()
                elif pl.get("type") == "done":
                    print(f"hook installati: {len(pl.get('hooked', []))} metodi")
                    for h in pl.get("hooked", []):
                        print(f"  {h}")
                    print("\nIn ascolto — premi i comandi nell'app...\n")
                    sys.stdout.flush()
            elif msg.get("type") == "error":
                print(f"errore script: {msg.get('stack') or msg.get('description')}", file=sys.stderr)

        script.on("message", on_message)
        script.load()
        deadline = time.time() + args.timeout
        try:
            while time.time() < deadline:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        script.unload()
        session.detach()
        return 0
    except ToolError as exc:
        print(f"errore: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
