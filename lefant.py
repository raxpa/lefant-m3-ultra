#!/usr/bin/env python3
"""lefant - controllo locale di robot aspirapolvere Lefant (protocollo Tuya).

Richiede device_id, local_key e IP del robot: vedi `lefant.py extract`
e il README per come ottenerli.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

import tinytuya

CONFIG_PATH = Path(os.environ.get("LEFANT_CONFIG", "~/.config/lefant/config.json")).expanduser()

# Schema DP verificato su Lefant M3 Ultra (fw v1.11.177):
# start=dp1+dp2 true, pause=dp2 false, dock=dp3 true, mode=dp4,
# status=dp5 (ro), clean_time=6, clean_area=7, battery=8, suction=9,
# cistern=10, is_charging=125, seek=13/27(?), canali AA-frame: 15,101-103,
# 120,150-160. Selezione stanze: frame 0x14 su dp15 (catturato via Frida).
# Stazione: frame "AA 00 02 00 <sub> <ck>" su dp158 (01=svuota, 02=lava, 05=stop).
DEFAULT_DPS = {
    "power": 1,
    "power_go": 2,
    "switch_charge": 3,
    "mode": 4,
    "status": 5,
    "clean_time": 6,
    "clean_area": 7,
    "battery": 8,
    "suction": 9,
    "cistern": 10,
    "seek": 13,
    "command_trans": 15,
    "station_cmd": 158,
    "fault": 28,
    "is_charging": 125,
}

# Id stanze decodificati da dp183 sulla mappa corrente (M3 Ultra).
ROOM_IDS = {
    "camera": 6, "camera da letto": 6, "letto": 6,
    "soggiorno": 8,
    "cucina": 9,
}

# Sottocomandi stazione (dp158, frame "AA 00 02 00 <sub> <ck>").
STATION_CMDS = {"empty": 0x01, "svuota": 0x01, "wash": 0x02, "lava": 0x02,
                "stop": 0x05, "interrompi": 0x05}


class CliError(RuntimeError):
    pass


def load_config() -> dict:
    cfg: dict = {}
    # fallback: devices.json prodotto da `python3 -m tinytuya wizard`
    for devfile in (CONFIG_PATH.with_name("devices.json"), Path("devices.json")):
        if devfile.is_file() and not cfg:
            try:
                first = json.loads(devfile.read_text())[0]
                cfg = {"device_id": first.get("id"), "local_key": first.get("key"),
                       "ip": first.get("ip"), "version": first.get("version")}
            except (json.JSONDecodeError, IndexError, TypeError):
                pass
    if CONFIG_PATH.is_file():
        try:
            cfg = {**cfg, **json.loads(CONFIG_PATH.read_text())}
        except json.JSONDecodeError as exc:
            raise CliError(f"Config non valida: {CONFIG_PATH} ({exc})")
    for env, key in (
        ("LEFANT_DEVICE_ID", "device_id"),
        ("LEFANT_LOCAL_KEY", "local_key"),
        ("LEFANT_IP", "ip"),
        ("LEFANT_VERSION", "version"),
    ):
        if os.environ.get(env):
            cfg[key] = os.environ[env]
    if "dps" not in cfg or not isinstance(cfg["dps"], dict):
        cfg["dps"] = {}
    return cfg


def save_config(cfg: dict) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2) + "\n")
    os.chmod(CONFIG_PATH, 0o600)


def dp_id(cfg: dict, name: str) -> int:
    try:
        return int(cfg["dps"].get(name, DEFAULT_DPS[name]))
    except KeyError:
        raise CliError(f"DP sconosciuto: {name!r}. Definiscilo in config[dps].")


def find_ip_by_id(device_id: str) -> str | None:
    found = tinytuya.deviceScan(byID=True, poll=False)
    entry = found.get(device_id)
    return entry.get("ip") if entry else None


def connect(args, cfg: dict) -> tinytuya.Device:
    device_id = args.device_id or cfg.get("device_id")
    local_key = args.key or cfg.get("local_key")
    ip = args.ip or cfg.get("ip")
    version = args.version or cfg.get("version") or 3.4
    if not device_id:
        raise CliError("device_id mancante. Usa `lefant.py scan`, poi configura device_id.")
    if not ip:
        print(f"IP non configurato, cerco {device_id} in rete...", file=sys.stderr)
        ip = find_ip_by_id(device_id)
        if not ip:
            raise CliError("Robot non trovato in LAN. Passa --ip o imposta ip in config.")
        print(f"Trovato: {ip}", file=sys.stderr)
    d = tinytuya.Device(device_id, ip, local_key or "", version=float(version))
    d.set_socketTimeout(8)
    return d


def get_status(d: tinytuya.Device) -> dict:
    data = d.status()
    if not isinstance(data, dict):
        raise CliError(f"Risposta inattesa dal robot: {data!r}")
    if "Error" in data and "dps" not in data:
        raise CliError(f"Errore dal robot: {data['Error']} - {data.get('Payload', '')}")
    return data


def cmd_scan(args) -> int:
    print("Scansione rete (broadcast UDP Tuya)...")
    devices = tinytuya.deviceScan(verbose=False, poll=False)
    if not devices:
        print("Nessun dispositivo Tuya trovato. Il robot deve essere acceso e sulla stessa rete.")
        return 1
    for ip, dev in sorted(devices.items()):
        print(f"{ip:15}  id={dev.get('gwId', '?'):24}  v{dev.get('version', '?')}  {dev.get('productKey', '')}")
    print("\nNota: device_id = gwId. La local_key non e' visibile: vedi `lefant.py extract`.")
    return 0


def cmd_status(args) -> int:
    cfg = load_config()
    d = connect(args, cfg)
    data = get_status(d)
    dps = data.get("dps", data)
    status_name = dps.get(str(dp_id(cfg, "status")))
    battery = dps.get(str(dp_id(cfg, "battery")))
    print(f"stato={status_name}  batteria={battery}%")
    for name, dp in sorted(DEFAULT_DPS.items()):
        val = dps.get(str(dp))
        if val is not None:
            print(f"  dp{dp:<3} {name:<14} = {val}")
    extra = {k: v for k, v in dps.items() if k.lstrip("-").isdigit() and int(k) not in DEFAULT_DPS.values()}
    if extra:
        print("Altri DP:")
        for k, v in sorted(extra.items(), key=lambda kv: int(kv[0])):
            print(f"  dp{k:<3} {'':14} = {v}")
    return 0


def cmd_dps(args) -> int:
    d = connect(args, load_config())
    print(json.dumps(get_status(d).get("dps", {}), indent=2))
    return 0


def _send(d: tinytuya.Device, values: dict[int, object]) -> dict:
    print(f"-> {values}")
    resp = d.set_multiple_values(values)
    print(f"<- {resp}")
    return resp if isinstance(resp, dict) else {}


def cmd_start(args) -> int:
    cfg = load_config()
    d = connect(args, cfg)
    _send(d, {dp_id(cfg, "power"): True, dp_id(cfg, "power_go"): True})
    return 0


def cmd_pause(args) -> int:
    cfg = load_config()
    _send(connect(args, cfg), {dp_id(cfg, "power_go"): False})
    return 0


def cmd_stop(args) -> int:
    return cmd_pause(args)


def cmd_dock(args) -> int:
    cfg = load_config()
    _send(connect(args, cfg), {dp_id(cfg, "switch_charge"): True})
    return 0


def cmd_fan(args) -> int:
    cfg = load_config()
    _send(connect(args, cfg), {dp_id(cfg, "suction"): args.level})
    return 0


def cmd_water(args) -> int:
    cfg = load_config()
    _send(connect(args, cfg), {dp_id(cfg, "cistern"): args.level})
    return 0


def cmd_mode(args) -> int:
    cfg = load_config()
    _send(connect(args, cfg), {dp_id(cfg, "mode"): args.value})
    return 0


def cmd_locate(args) -> int:
    cfg = load_config()
    _send(connect(args, cfg), {dp_id(cfg, "seek"): True})
    return 0


def room_frame(rooms: list[int], passes: int) -> bytes:
    """Frame 'seleziona stanze' (cmd 0x14 su dp15), formato catturato dall'app."""
    body = bytes([0x14, passes, len(rooms), *rooms])
    return b"\xaa" + struct.pack(">H", len(body)) + body + bytes([sum(body) & 0xFF])


def room_id(name: str) -> int:
    try:
        return int(name)
    except ValueError:
        key = name.lower().strip()
        if key in ROOM_IDS:
            return ROOM_IDS[key]
        raise CliError(f"Stanza sconosciuta: {name!r}. Note: {sorted(set(ROOM_IDS))} o id numerico.")


def cmd_clean_rooms(args) -> int:
    cfg = load_config()
    d = connect(args, cfg)
    if args.hex:
        value = base64.b64encode(bytes.fromhex(args.hex)).decode()
    else:
        ids = [room_id(r) for r in args.rooms]
        if not ids:
            raise CliError("Indica almeno una stanza, es: clean-rooms cucina soggiorno")
        value = base64.b64encode(room_frame(ids, args.passes)).decode()
        print(f"stanze={ids} passate={args.passes} frame={value}")
    # sequenza catturata via Frida dall'app: resume -> reset -> frame stanze -> mode
    _send(d, {dp_id(cfg, "power_go"): True})
    time.sleep(0.8)
    _send(d, {dp_id(cfg, "power"): False})
    time.sleep(0.8)
    _send(d, {dp_id(cfg, "command_trans"): value})
    time.sleep(0.8)
    _send(d, {dp_id(cfg, "mode"): "CleanModeSectorbased"})
    return 0


def cmd_station(args) -> int:
    cfg = load_config()
    sub = STATION_CMDS[args.action]
    body = bytes([0x00, sub])
    frame = b"\xaa" + struct.pack(">H", len(body)) + body + bytes([sum(body) & 0xFF])
    value = base64.b64encode(frame).decode()
    print(f"azione={args.action} frame={frame.hex()}")
    _send(connect(args, cfg), {dp_id(cfg, "station_cmd"): value})
    return 0


def cmd_raw(args) -> int:
    d = connect(args, load_config())
    try:
        value = json.loads(args.value)
    except json.JSONDecodeError:
        value = args.value
    _send(d, {args.dp: value})
    return 0


def cmd_monitor(args) -> int:
    cfg = load_config()
    d = connect(args, cfg)
    d.set_socketPersistent(True)
    d.set_socketTimeout(10)
    print("Monitor DP attivo (Ctrl+C per uscire). Premi un comando nell'app per vedere i DP che cambiano.")
    last = get_status(d).get("dps", {})
    print(f"stato iniziale: {json.dumps(last)}")
    try:
        while True:
            try:
                payload = d.receive()
            except (TimeoutError, ConnectionError):
                payload = None
            if isinstance(payload, dict) and "dps" in payload:
                now = payload["dps"]
                if args.all:
                    diff = now
                else:
                    diff = {k: v for k, v in now.items() if last.get(k) != v}
                    last.update(now)
                print(f"{time.strftime('%H:%M:%S')}  {json.dumps(diff)}")
            else:
                try:
                    d.heartbeat()
                except Exception as exc:
                    print(f"heartbeat fallito: {exc}; riconnetto...")
                    d.close()
                    time.sleep(2)
                    d = connect(args, cfg)
                    d.set_socketPersistent(True)
                    d.set_socketTimeout(10)
    except KeyboardInterrupt:
        print("\nBye.")
    return 0


def cmd_config(args) -> int:
    cfg = load_config()
    if args.set:
        for pair in args.set:
            key, _, val = pair.partition("=")
            if not val:
                raise CliError(f"Formato atteso chiave=valore, ricevuto {pair!r}")
            if key.startswith("dps."):
                cfg["dps"][key[4:]] = int(val)
            else:
                cfg[key] = int(val) if val.isdigit() else (float(val) if key == "version" else val)
        save_config(cfg)
        print(f"Salvato in {CONFIG_PATH}")
    cfg_out = dict(cfg)
    if cfg_out.get("local_key"):
        cfg_out["local_key"] = cfg_out["local_key"][:4] + "…"
    print(json.dumps(cfg_out, indent=2))
    return 0


def cmd_extract(args) -> int:
    script = Path(__file__).resolve().parent / "tools" / "extract_keys.py"
    if not script.is_file():
        raise CliError(f"{script} non trovato.")
    return subprocess.call([sys.executable, str(script), *sys.argv[2:]])


def main() -> int:
    p = argparse.ArgumentParser(prog="lefant", description=__doc__)
    p.add_argument("--device-id", "--id", help="Tuya device id (gwId)")
    p.add_argument("--key", help="local key (16 caratteri)")
    p.add_argument("--ip", help="indirizzo IP del robot")
    p.add_argument("--version", type=float, help="versione protocollo Tuya (3.1/3.3/3.4/3.5)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("scan", help="trova dispositivi Tuya in LAN (non serve la key)")
    sub.add_parser("status", help="stato riassuntivo del robot")
    sub.add_parser("dps", help="dump JSON di tutti i DP")
    mon = sub.add_parser("monitor", help="osserva i cambiamenti dei DP in tempo reale")
    mon.add_argument("--all", action="store_true", help="stampa tutti i pacchetti, non solo i cambiamenti")
    sub.add_parser("start", help="avvia pulizia")
    sub.add_parser("pause", help="pausa")
    sub.add_parser("stop", help="ferma")
    sub.add_parser("dock", help="torna alla base")
    fan = sub.add_parser("fan", help="potenza aspirazione")
    fan.add_argument("level", help="closed | gentle | normal | strong | superStrong")
    water = sub.add_parser("water", help="livello acqua mocio")
    water.add_argument("level", help="closed | low | middle | high")
    mode = sub.add_parser("mode", help="imposta modalità di lavoro")
    mode.add_argument("value", help="smart | zone | pose | fastmapping | CleanModeSectorbased | chargego")
    sub.add_parser("locate", help="fa suonare il robot")
    rooms = sub.add_parser("clean-rooms", help="pulizia di stanze specifiche")
    rooms.add_argument("rooms", nargs="*",
                       help="stanze: cucina, soggiorno, camera o id numerici")
    rooms.add_argument("--passes", type=int, default=1, help="numero di passate per stanza")
    rooms.add_argument("--hex", help="frame raw esadecimale (alternativa a rooms)")
    station = sub.add_parser("station", help="comandi della base di ricarica")
    station.add_argument("action", choices=sorted(STATION_CMDS),
                         help="empty=svuota | wash=lava mop | stop=interrompi")
    raw = sub.add_parser("raw", help="invia un DP arbitrario")
    raw.add_argument("dp", type=int)
    raw.add_argument("value", help="valore JSON (true, 5, \"smart\"...)")
    cfg_cmd = sub.add_parser("config", help="mostra/imposta la configurazione")
    cfg_cmd.add_argument("--set", nargs="*", metavar="CHIAVE=VALORE")
    sub.add_parser("extract", help="estrai local_key dall'app Lefant (emulatore Android + Frida)")

    args = p.parse_args()
    try:
        return {
            "scan": cmd_scan, "status": cmd_status, "dps": cmd_dps, "monitor": cmd_monitor,
            "start": cmd_start, "pause": cmd_pause, "stop": cmd_stop, "dock": cmd_dock,
            "fan": cmd_fan, "water": cmd_water, "mode": cmd_mode, "locate": cmd_locate,
            "clean-rooms": cmd_clean_rooms, "station": cmd_station, "raw": cmd_raw,
            "config": cmd_config, "extract": cmd_extract,
        }[args.cmd](args)
    except CliError as exc:
        print(f"errore: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
