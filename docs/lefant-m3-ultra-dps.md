# Lefant M3 Ultra — Tuya local DP map (verified)

🇮🇹 [Versione italiana](lefant-m3-ultra-dps.it.md)

Community-verified datapoint map for the **Lefant M3 Ultra** robot vacuum
(LiDAR dToF + wash/empty self-cleaning dock), controlled locally with the
standard Tuya protocol (tested with tinytuya).

| | |
|---|---|
| Model | Lefant M3 Ultra |
| Tuya productKey | `aacbdfk00qgygods` |
| Firmware | v1.11.177 |
| Protocol | Tuya **3.3** (TCP 6668, no session-key negotiation) |
| OEM app | Lefant (`com.yunshi.robotlife`, Tuya OEM app) |
| Related schema | similar to M210 Pro Omni family but **different low DP ids** |

## Scalar datapoints

| DP | Name | Type | Access | Values / meaning |
|----|------|------|--------|------------------|
| 1 | `switch_go` | bool | **wo** | start trigger (see sequences below) |
| 2 | `power_go` | bool | **wo** | `true` = resume, `false` = pause |
| 3 | `switch_charge` | bool | **wo** | `true` = return to dock → `goto_charge` |
| 4 | `mode` | enum | rw | `smart`, `chargego`, `zone`, `pose`, `fastmapping`, `CleanModeSectorbased` |
| 5 | `status` | enum | ro | see status table below |
| 6 | `clean_time` | int | ro | minutes of current/last run |
| 7 | `clean_area` | int | ro | m² of current/last run |
| 8 | `battery` | int | ro | 0–100 % |
| 9 | `suction` | enum | rw | `closed`, `gentle`, `normal`, `strong`, `superStrong` |
| 10 | `cistern` | enum | rw | water level: `closed`, `low`, `middle`, `high` |
| 13 | `seek` | bool | wo | locate beep (13 or 27 — not fully confirmed) |
| 27 | `seek` | bool | wo | alternate seek candidate |
| 28 | `fault` | int | ro | fault code |
| 110 | session | raw | wo | announce frame `AA 00 18 00 01 <devid ascii hex> 77` sent by the app before commands (probably optional) |
| 125 | `is_charging` | bool | ro | docked/charging flag |
| 150 | `personalized_cleaning` | raw | ro(rw?) | room-list reports (`AA 00 07 …` frames) |
| 152 | `cleaning_sequence` | raw | ? | room order (untested) |
| 158 | station cmd | raw | rw | dock/station commands — see below |
| 162 | — | int | ro | set to 1 during sector cleaning |
| 182 | map data | raw | ro | binary map blobs (non-AA format) |
| 183 | room names | raw | ro | map id → room name (sent after map edits) |
| 15, 101–103, 120, 150–160 | AA-frame channels | raw | mixed | multi-purpose binary channels |

> **Write-only DPs**: `dp2` and `dp3` never appear in status reports — they
> are commands, not state. A DP monitor will only show them if the *robot*
> echoes them (it doesn't); that's why they look "invisible".

## Status values (dp5)

`standby`, `smart`, `paused`, `goto_charge`, `charging`, `charge_done`,
`relocating`, `sleep`, `wash_mop`, `drying`, `dust_collection`,
`fastmaping` (sic, firmware typo), `fastmaping_paused`, plus the M210
family enum values (`pos_unreach`, `goto_charge_succ`, …).

## Verified command sequences

All commands were captured with a Frida hook on the app's
`AbsThingDevice.publishDps`/`sendCommand` and replayed successfully over LAN.

| Action | Write |
|--------|-------|
| Start cleaning (from dock) | `{"1": true, "2": true}` |
| Pause | `{"2": false}` |
| Resume | `{"2": true}` |
| Return to dock | `{"3": true}` → `goto_charge` |
| Set work mode | `{"4": "<mode>"}` |
| Fan speed | `{"9": "<level>"}` |
| Water level | `{"10": "<level>"}` |
| Fast mapping | `{"4": "fastmapping"}` |

### Room (sector) cleaning — `CleanModeSectorbased`

The app sends this **exact sequence** (one `publishDps` per line, ~1 s apart):

```
{"2": true}                                  # resume
{"1": false}                                 # reset current task
{"15": "<b64 AA-frame 0x14>"}                # room selection frame on dp15
{"4": "CleanModeSectorbased"}                # sector mode
```

Frame format on **dp15** (base64-encoded in the DP value):

```
AA 00 <len16> 14 <passes> <nrooms> <roomId…> <checksum>
checksum = sum(bytes after len) & 0xFF
```

Example — one pass over room `06`: `AA 00 04 14 01 01 06 1C`
(`0x14+0x01+0x01+0x06 = 0x1C`).

Room ids are map-specific; the map's `id → name` list is reported on
**dp183** after every map save. The `passes` byte supports repeat cleaning
("clean kitchen twice" = `passes=2`).

> `zone`/`pose` modes exist but their coordinate payload goes through a
> cloud-only channel — not yet reproducible locally.

### Dock / station commands — dp158

Command frame (write to **dp158**, base64):

```
AA 00 02 00 <sub> <checksum = sub>
```

| `sub` | Action | Verified |
|-------|--------|----------|
| `01` | Empty dust bin → `dust_collection` | ✅ |
| `02` | Wash mops → `wash_mop` | ✅ |
| `05` | Stop current station task | ✅ (→ `drying`) |

> Key gotcha: `dp158` also emits **report** frames
> (`AA 00 07 01 00 00 00 00 00 01 02` for dust collection). Replaying a
> report frame does nothing — only the `AA 00 02 00 …` command form works.

## AA-frame convention

Binary payloads on several DPs share a simple envelope:

```
AA 00 <u16 length of body> <body> <checksum>
checksum = sum(body bytes) & 0xFF
```

Body first byte is a message type: `0x14` room select, `0x39` map request,
`0x01` start/stop-style commands, `0x07` room-list / station reports, …
