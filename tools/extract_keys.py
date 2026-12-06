#!/usr/bin/env python3
"""Estrae device_id e local_key dall'app Lefant in esecuzione su un
emulatore Android, senza spostare il robot dall'app ufficiale.

Flusso (macOS):
  1. adb individua l'emulatore
  2. frida-server viene pushato/avviato sull'emulatore (serve `adb root`,
     quindi un AVD con immagine "Google APIs", non Play Store)
  3. Frida si attacca all'app com.yunshi.robotlife ed enumera i DeviceBean
  4. I risultati vengono salvati in ~/.config/lefant/config.json
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from threading import Event

PACKAGE = "com.yunshi.robotlife"
TOOLS_DIR = Path(__file__).resolve().parent
AGENT_PATH = TOOLS_DIR / "devicebean_agent.ts"
CONFIG_PATH = Path(os.environ.get("LEFANT_CONFIG", "~/.config/lefant/config.json")).expanduser()

ABI_MAP = {"arm64-v8a": "arm64", "armeabi-v7a": "arm", "armeabi": "arm", "x86": "x86", "x86_64": "x86_64"}


class ToolError(RuntimeError):
    pass


def run(cmd: list[str], timeout: float = 20) -> str:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        raise ToolError(f"Eseguibile non trovato: {cmd[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ToolError(f"Timeout: {' '.join(cmd[:3])}") from exc
    if res.returncode:
        raise ToolError((res.stderr or res.stdout or "comando fallito").strip())
    return res.stdout.strip()


def locate_adb(explicit: str | None) -> str:
    candidates = [
        explicit,
        str(TOOLS_DIR.parent / "android" / "sdk" / "platform-tools" / "adb"),
        shutil.which("adb"),
    ]
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if sdk:
        candidates.append(str(Path(sdk) / "platform-tools" / "adb"))
    candidates.append(str(Path("~/Library/Android/sdk/platform-tools/adb").expanduser()))
    for c in candidates:
        if c and Path(c).is_file():
            return c
    raise ToolError("adb non trovato. Installa Android Studio / platform-tools oppure passa --adb.")


def select_serial(adb: str, requested: str | None) -> str:
    rows = [r.split() for r in run([adb, "devices"]).splitlines()[1:] if len(r.split()) >= 2]
    devices = {r[0]: r[1] for r in rows}
    if requested:
        if devices.get(requested) != "device":
            raise ToolError(f"ADB {requested!r} non autorizzato/online (stato: {devices.get(requested, 'assente')}).")
        return requested
    ready = [s for s, st in devices.items() if st == "device"]
    emulators = [s for s in ready if s.startswith("emulator-")]
    if len(emulators) == 1:
        return emulators[0]
    if len(ready) == 1:
        return ready[0]
    if not ready:
        raise ToolError("Nessun dispositivo adb. Avvia l'emulatore Android e riprova.")
    raise ToolError("Piu' dispositivi adb trovati, usa --serial: " + ", ".join(ready))


def check_app(adb: str, serial: str) -> int:
    prefix = [adb, "-s", serial]
    if not run([*prefix, "shell", "pm", "path", PACKAGE]).startswith("package:"):
        raise ToolError(
            f"{PACKAGE} non installato sull'emulatore. Installa l'APK Lefant "
            "(immagini AVD senza Play Store non hanno lo store: scarica l'APK e fai `adb install`)."
        )
    pids = run([*prefix, "shell", "pidof", PACKAGE]).split()
    if not pids:
        raise ToolError(f"{PACKAGE} non in esecuzione. Aprila, fai login e carica la lista device.")
    return int(pids[0])


def frida_module():
    try:
        import frida  # type: ignore
        return frida
    except ImportError as exc:
        raise ToolError("Modulo frida mancante: pip install frida") from exc


def frida_server_running(adb: str, serial: str) -> bool:
    out = run([adb, "-s", serial, "shell", "pidof frida-server || true"])
    return bool(out.split())


def download_frida_server(version: str, abi: str) -> Path:
    arch = ABI_MAP.get(abi)
    if not arch:
        raise ToolError(f"ABI non gestita: {abi}")
    dest = TOOLS_DIR / f"frida-server-{version}-android-{arch}"
    if dest.is_file():
        return dest
    url = f"https://github.com/frida/frida/releases/download/{version}/frida-server-{version}-android-{arch}.xz"
    print(f"Scarico {url}")
    try:
        blob = urllib.request.urlopen(url, timeout=60).read()
    except Exception as exc:
        raise ToolError(f"Download frida-server fallito: {exc}") from exc
    dest.write_bytes(lzma.decompress(blob))
    return dest


def ensure_frida_server(adb: str, serial: str, server_path: str | None) -> None:
    frida = frida_module()
    prefix = [adb, "-s", serial]
    if frida_server_running(adb, serial):
        return
    print("frida-server non attivo: provo a installarlo sull'emulatore...")
    try:
        run([*prefix, "root"], timeout=10)
    except ToolError:
        raise ToolError(
            "`adb root` non riuscito: serve un AVD con immagine 'Google APIs' "
            "(non Play Store), oppure un dispositivo rooted."
        )
    abi = run([*prefix, "shell", "getprop", "ro.product.cpu.abi"])
    if server_path:
        local = Path(server_path)
        if not local.is_file():
            raise ToolError(f"frida-server non trovato: {local}")
    else:
        local = download_frida_server(frida.__version__, abi)
    run([*prefix, "push", str(local), "/data/local/tmp/frida-server"])
    run([*prefix, "shell", "chmod 755 /data/local/tmp/frida-server"])
    subprocess.Popen(
        [*prefix, "shell", "nohup /data/local/tmp/frida-server >/dev/null 2>&1 &"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(20):
        time.sleep(0.5)
        if frida_server_running(adb, serial):
            return
    raise ToolError("frida-server non parte sull'emulatore.")


def build_agent(path: Path | None = None) -> str:
    frida = frida_module()
    bridge = TOOLS_DIR / "node_modules" / "frida-java-bridge"
    if not bridge.is_dir():
        raise ToolError("frida-java-bridge mancante: npm install frida-java-bridge dentro tools/")
    diagnostics: list[str] = []
    try:
        compiler = frida.Compiler()
        compiler.on("diagnostics", lambda d: diagnostics.append(str(d)))
        return compiler.build(str(path or AGENT_PATH), project_root=str(TOOLS_DIR))
    except Exception as exc:
        detail = "\n".join(diagnostics)
        raise ToolError(f"Compilazione agent fallita: {exc}\n{detail}") from exc


def extract(pid: int, timeout: float, probe: bool = False, probe_instances: bool = False) -> list[dict]:
    frida = frida_module()
    agent = None
    if probe:
        agent = TOOLS_DIR / "probe_classes.ts"
    elif probe_instances:
        agent = TOOLS_DIR / "probe_instances.ts"
    bundle = build_agent(agent)
    device = frida.get_usb_device(timeout=10000)
    session = device.attach(pid)
    script = session.create_script(bundle)
    records: dict[str, dict] = {}
    errors: list[str] = []
    done = Event()

    def on_message(msg, _data):
        if msg.get("type") == "send":
            payload = msg.get("payload", {})
            if payload.get("type") == "device" and payload.get("device_id"):
                records[payload["device_id"]] = payload
            elif payload.get("type") == "classes":
                for cls in payload.get("classes", []):
                    print(f"  classe: {cls}")
            elif payload.get("type") == "instance":
                print(f"  {payload.get('cls')}: {json.dumps(payload.get('fields', {}), ensure_ascii=False)}")
            elif payload.get("type") == "info":
                print(f"  {payload.get('cls')}: {payload.get('hits')} istanze")
            elif payload.get("type") == "error":
                errors.append(str(payload.get("error")))
                done.set()
            elif payload.get("type") == "complete":
                done.set()
        elif msg.get("type") == "error":
            errors.append(str(msg.get("stack") or msg.get("description") or "errore script Frida"))
            done.set()

    script.on("message", on_message)
    script.load()
    if not done.wait(timeout):
        raise ToolError(f"Enumerazione DeviceBean non conclusa entro {timeout:g}s.")
    if errors:
        raise ToolError("Frida: " + errors[0])
    script.unload()
    session.detach()
    return sorted(records.values(), key=lambda r: (r.get("name", "").casefold(), r["device_id"]))


def mac_norm(mac: str) -> str:
    cleaned = re.sub(r"[:-]", "", mac or "").upper()
    return cleaned if len(cleaned) == 12 and re.fullmatch(r"[0-9A-F]+", cleaned) else ""


def ip_from_mac(mac: str) -> str | None:
    target = mac_norm(mac)
    if not target:
        return None
    pairs = [target[i:i+2].lstrip("0") or "0" for i in range(0, 12, 2)]
    for line in run(["arp", "-a"]).splitlines():
        m = re.match(r"\? \((\d+\.\d+\.\d+\.\d+)\) at ([0-9a-f:]+)", line)
        if not m:
            continue
        macs = [p.lstrip("0") or "0" for p in m.group(2).split(":")]
        if macs == pairs:
            return m.group(1)
    return None


def ip_from_scan(device_id: str) -> str | None:
    try:
        import tinytuya
        found = tinytuya.deviceScan(byID=True, poll=False)
        entry = found.get(device_id)
        return entry.get("ip") if entry else None
    except Exception:
        return None


def usable_ip(ip: str) -> bool:
    try:
        a = ipaddress.IPv4Address(ip)
    except ValueError:
        return False
    return not (a.is_unspecified or a.is_multicast or a.is_loopback or a.is_link_local)


def merge_config(rec: dict, ip: str | None) -> Path:
    cfg = {}
    if CONFIG_PATH.is_file():
        try:
            cfg = json.loads(CONFIG_PATH.read_text())
        except json.JSONDecodeError:
            pass
    cfg.update({
        "device_id": rec["device_id"],
        "local_key": rec["local_key"],
        "ip": ip or cfg.get("ip", ""),
    })
    cfg.setdefault("version", 3.4)
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2) + "\n")
    os.chmod(CONFIG_PATH, 0o600)
    return CONFIG_PATH


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--adb", help="percorso adb")
    p.add_argument("--serial", help="seriale emulatore/dispositivo adb")
    p.add_argument("--frida-server", help="binario frida-server locale (altrimenti scaricato)")
    p.add_argument("--timeout", type=float, default=30)
    p.add_argument("--probe", action="store_true", help="elenca le classi 'device bean' caricate")
    p.add_argument("--probe-instances", action="store_true", help="dumpa istanze bean e getter")
    p.add_argument("--show-key", action="store_true", help="mostra la local key in chiaro")
    p.add_argument("--no-save", action="store_true", help="non scrivere il config")
    args = p.parse_args()

    try:
        adb = locate_adb(args.adb)
        serial = select_serial(adb, args.serial)
        print(f"Dispositivo adb: {serial}")
        pid = check_app(adb, serial)
        print(f"{PACKAGE} in esecuzione (pid {pid})")
        ensure_frida_server(adb, serial, args.frida_server)
        records = extract(pid, args.timeout, probe=args.probe, probe_instances=args.probe_instances)
        if args.probe or args.probe_instances:
            return 0
        if not records:
            raise ToolError(
                "Nessun DeviceBean trovato. Nell'app Lefant apri la schermata con la lista "
                "dei dispositivi (o la pagina del robot), poi rilancia."
            )
        for rec in records:
            ip = ip_from_mac(rec.get("mac", "")) or ip_from_scan(rec["device_id"])
            key = rec["local_key"] if args.show_key else rec["local_key"][:4] + "…"
            print(f"\n{rec.get('name') or '(senza nome)'}\n  device_id : {rec['device_id']}\n"
                  f"  local_key : {key}\n  mac       : {rec.get('mac') or '-'}\n"
                  f"  ip (LAN)  : {ip or 'non risolto (usa `lefant.py scan`)'}")
            if not args.no_save:
                path = merge_config(rec, ip if ip and usable_ip(ip) else None)
                print(f"  salvato   : {path}")
        return 0
    except ToolError as exc:
        print(f"errore: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
