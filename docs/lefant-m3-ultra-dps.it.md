# Lefant M3 Ultra — mappa DP Tuya locale (verificata)

🇬🇧 [English version](lefant-m3-ultra-dps.md)

Mappa dei datapoint verificata sul campo per il robot aspirapolvere
**Lefant M3 Ultra** (LiDAR dToF + dock con lavaggio/svuotamento),
controllato localmente con il protocollo Tuya standard (testato con
tinytuya).

| | |
|---|---|
| Modello | Lefant M3 Ultra |
| Tuya productKey | `aacbdfk00qgygods` |
| Firmware | v1.11.177 |
| Protocollo | Tuya **3.3** (TCP 6668, nessuna negoziazione session key) |
| App OEM | Lefant (`com.yunshi.robotlife`, app OEM Tuya) |
| Schema correlato | simile alla famiglia M210 Pro Omni ma **id DP bassi diversi** |

## Datapoint scalari

| DP | Nome | Tipo | Accesso | Valori / significato |
|----|------|------|---------|----------------------|
| 1 | `switch_go` | bool | **wo** | trigger di start (vedi sequenze sotto) |
| 2 | `power_go` | bool | **wo** | `true` = ripresa, `false` = pausa |
| 3 | `switch_charge` | bool | **wo** | `true` = torna alla base → `goto_charge` |
| 4 | `mode` | enum | rw | `smart`, `chargego`, `zone`, `pose`, `fastmapping`, `CleanModeSectorbased` |
| 5 | `status` | enum | ro | vedi tabella stati sotto |
| 6 | `clean_time` | int | ro | minuti pulizia corrente/ultima |
| 7 | `clean_area` | int | ro | m² pulizia corrente/ultima |
| 8 | `battery` | int | ro | 0–100 % |
| 9 | `suction` | enum | rw | `closed`, `gentle`, `normal`, `strong`, `superStrong` |
| 10 | `cistern` | enum | rw | livello acqua: `closed`, `low`, `middle`, `high` |
| 13 | `seek` | bool | wo | beep di localizzazione (13 o 27 — non confermato al 100%) |
| 27 | `seek` | bool | wo | candidato alternativo per seek |
| 28 | `fault` | int | ro | codice di errore |
| 110 | session | raw | wo | frame di annuncio `AA 00 18 00 01 <devid ascii hex> 77` inviato dall'app prima dei comandi (probabilmente opzionale) |
| 125 | `is_charging` | bool | ro | flag agganciato/in carica |
| 150 | `personalized_cleaning` | raw | ro(rw?) | report lista stanze (frame `AA 00 07 …`) |
| 152 | `cleaning_sequence` | raw | ? | ordine stanze (non testato) |
| 158 | comando stazione | raw | rw | comandi dock/stazione — vedi sotto |
| 162 | — | int | ro | a 1 durante la pulizia a settori |
| 182 | dati mappa | raw | ro | blob mappa binari (formato non-AA) |
| 183 | nomi stanze | raw | ro | mappa id → nome stanza (inviata dopo modifiche alla mappa) |
| 15, 101–103, 120, 150–160 | canali AA-frame | raw | misti | canali binari multi-scopo |

> **DP write-only**: `dp2` e `dp3` non appaiono mai nei report di stato —
> sono comandi, non stato. Un monitor DP li mostrerebbe solo se il *robot*
> li riecheggiasse (non lo fa): ecco perché sembrano "invisibili".

## Valori di stato (dp5)

`standby`, `smart`, `paused`, `goto_charge`, `charging`, `charge_done`,
`relocating`, `sleep`, `wash_mop`, `drying`, `dust_collection`,
`fastmaping` (sic, refuso del firmware), `fastmaping_paused`, più i valori
dell'enum della famiglia M210 (`pos_unreach`, `goto_charge_succ`, …).

## Sequenze di comando verificate

Tutti i comandi sono stati catturati con un hook Frida su
`AbsThingDevice.publishDps`/`sendCommand` dell'app e replicati con
successo via LAN.

| Azione | Scrittura |
|--------|-----------|
| Avvia pulizia (dalla base) | `{"1": true, "2": true}` |
| Pausa | `{"2": false}` |
| Ripresa | `{"2": true}` |
| Ritorno alla base | `{"3": true}` → `goto_charge` |
| Modalità di lavoro | `{"4": "<mode>"}` |
| Aspirazione | `{"9": "<level>"}` |
| Livello acqua | `{"10": "<level>"}` |
| Mappatura rapida | `{"4": "fastmapping"}` |

### Pulizia stanze (a settori) — `CleanModeSectorbased`

L'app invia questa **sequenza esatta** (un `publishDps` per riga, ~1 s di
distanza):

```
{"2": true}                                  # ripresa
{"1": false}                                 # reset task corrente
{"15": "<b64 AA-frame 0x14>"}                # frame selezione stanza su dp15
{"4": "CleanModeSectorbased"}                # modo settori
```

Formato del frame su **dp15** (codificato base64 nel valore del DP):

```
AA 00 <len16> 14 <passate> <n_stanze> <id_stanze…> <checksum>
checksum = somma(byte dopo len) & 0xFF
```

Esempio — una passata sulla stanza `06`: `AA 00 04 14 01 01 06 1C`
(`0x14+0x01+0x01+0x06 = 0x1C`).

Gli id stanza sono specifici della mappa; la lista `id → nome` viene
riportata su **dp183** a ogni salvataggio della mappa. Il byte `passate`
supporta la pulizia ripetuta ("pulisci la cucina due volte" = `passate=2`).

> I modi `zone`/`pose` esistono ma il payload delle coordinate passa per
> un canale cloud-only — non ancora riproducibile in locale.

### Comandi dock / stazione — dp158

Frame di comando (scrittura su **dp158**, base64):

```
AA 00 02 00 <sub> <checksum = sub>
```

| `sub` | Azione | Verificato |
|-------|--------|------------|
| `01` | Svuota contenitore → `dust_collection` | ✅ |
| `02` | Lava mop → `wash_mop` | ✅ |
| `05` | Interrompi task stazione | ✅ (→ `drying`) |

> Trappola chiave: `dp158` emette anche frame di **report**
> (`AA 00 07 01 00 00 00 00 00 01 02` per lo svuotamento). Replicare un
> frame di report non fa nulla — funziona solo la forma di comando
> `AA 00 02 00 …`.

## Convenzione dei frame AA

I payload binari su vari DP condividono una busta semplice:

```
AA 00 <u16 lunghezza body> <body> <checksum>
checksum = somma(byte del body) & 0xFF
```

Il primo byte del body è il tipo di messaggio: `0x14` selezione stanze,
`0x39` richiesta mappa, `0x01` comandi tipo start/stop, `0x07` report
stanze/stazione, …
