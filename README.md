# Lefant — controllo locale da Mac

CLI Python per controllare un robot aspirapolvere Lefant (testato come target: **M3 Ultra**)
direttamente dalla rete locale, senza passare dal cloud, usando il protocollo Tuya
(l'app Lefant è una OEM app Tuya — il robot parla Tuya sulla porta TCP 6668).

I comandi vanno direttamente al robot via Wi-Fi. Il cloud serve **una sola volta**,
per ottenere la `local_key`.

## Requisiti

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Alias comodo: `alias lefant="python3 ~/Documents/GitHub/Lefant/lefant.py"`

## Passo 1 — trova il robot in rete

```bash
python3 lefant.py scan
```

Mostra `device_id` (gwId), IP e versione protocollo Tuya di tutti i dispositivi
Tuya sulla LAN. **Non serve la local key.**

## Passo 2 — ottieni la local key

Il robot è abbinato all'app Lefant: la key non è accessibile da un normale progetto
Tuya IoT. Quattro opzioni, in ordine di convenienza:

### 0. QR "Link App Account" (prova da 5 minuti, non sempre supportata)

1. Account gratuito su <https://platform.tuya.com> → *Cloud → Development* →
   nuovo progetto, data center **Central Europe**.
2. Tab *Devices* → **Link App Account** → appare un QR code.
3. Nell'app Lefant cerca uno scanner QR (tasto "+" → Scan/Scansiona, oppure
   in *Io → impostazioni*) e scansiona il QR.
4. Se il link riesce, i device compaiono nel progetto e la local key si legge
   in *API Explorer* (Device Management → dettaglio device) o con
   `python3 -m tinytuya wizard`.

Non tutte le OEM app espongono lo scanner: se non lo trovi, passa alle opzioni
seguenti.

### A. Smart Life (la più facile, ma il robot lascia l'app Lefant)

1. Rimuovi il robot dall'app Lefant e abbinalo a **Smart Life** (sono dispositivi
   Tuya: pairing identico, stesso Wi-Fi 2.4 GHz).
2. Crea un progetto gratuito su <https://platform.tuya.com> (data center Europa),
   poi *Cloud → Development → Devices → Link App Account* e scansiona il QR
   con Smart Life.
3. `python3 -m tinytuya wizard` dentro il venv: inserisci API key/secret del
   progetto — scarica device_id + local_key + IP e li salva in `devices.json`.
4. Alternativa senza account developer: il tool
   [vineetchoudhary/tuya-local-key](https://github.com/vineetchoudhary/tuya-local-key)
   (login via QR dell'app Smart Life).

Attenzione: con Smart Life alcune funzioni specifiche Lefant (mappa, lavaggio mocio
della stazione, ecc.) potrebbero non apparire. La pulizia di base funziona sempre.
Per tornare all'app Lefant basta ri-abbinarlo (la key **cambia**: va riletta).

### B. Estrazione dall'app Lefant via emulatore Android + Frida

Il robot **resta abbinato all'app Lefant**. L'ambiente è già pronto in
`android/` (SDK + AVD + APK ufficiale da useerobot.com):

```bash
./tools/emulator.sh                  # avvia l'AVD (immagine Google APIs, adb root ok)
# nell'emulatore: apri Lefant, login, apri la lista dispositivi
python3 lefant.py extract            # estrae device_id/local_key e salva in config
```

L'estrattore trova adb in `android/sdk/platform-tools`, avvia frida-server
sull'emulatore, attacca l'app (`com.yunshi.robotlife`) ed enumera i
`DeviceBean` in memoria. Serve che l'app abbia caricato i device: fai login
e apri la schermata del robot prima di lanciare extract.

Ispirato a [hectorzin/Lefant-Home-Assistant-LocalTuya](https://github.com/hectorzin/Lefant-Home-Assistant-LocalTuya)
(validato su M210 Pro Omni; M3 Ultra non è nella lista testata ma il meccanismo
è generico sui `DeviceBean`).

### C. Config manuale

Se hai già i dati da un'altra fonte:

```bash
python3 lefant.py config --set device_id=XXX local_key=YYY ip=192.168.1.ZZ version=3.5
```

## Uso

```bash
lefant status          # stato, batteria, DP noti
lefant dps             # dump JSON completo dei datapoint
lefant monitor [--all] # watch dei DP in tempo reale (--all = anche riscritture)
lefant start           # avvia pulizia (dp1+dp2)
lefant pause / stop    # pausa (dp2=false)
lefant dock            # ritorno alla base (dp3=true)
lefant mode fastmapping         # mappatura rapida
lefant fan strong      # aspirazione: closed|gentle|normal|strong|superStrong
lefant water middle    # acqua: closed|low|middle|high
lefant locate          # il robot suona (dp13)
lefant clean-rooms cucina            # pulizia stanza (o id numerici)
lefant clean-rooms soggiorno camera  # più stanze
lefant clean-rooms cucina --passes 2 # stessa stanza, 2 passate
lefant station empty   # svuota contenitore (dp158 sub=01)
lefant station wash    # lava mop (dp158 sub=02)
lefant station stop    # interrompi task stazione (dp158 sub=05)
lefant raw 9 strong    # invia un DP arbitrario (per sperimentare)
lefant config          # mostra config (key mascherata)
```

## Mappa DP verificata su M3 Ultra (fw v1.11.177)

| DP | Significato | Note |
|----|-------------|------|
| 1  | switch_go | rw bool — start: `1=true; 2=true` |
| 2  | pause/resume (power_go) | wo — `false`=pausa, `true`=ripresa |
| 3  | switch_charge (dock) | wo — `true`=torna alla base |
| 4  | mode | rw enum: smart, zone, pose, fastmapping, CleanModeSectorbased, chargego |
| 5  | status | ro enum: standby, smart, paused, goto_charge, charging, wash_mop, drying, dust_collection, relocating, fastmaping... |
| 6  | clean_time | ro minuti ultima/corrente pulizia |
| 7  | clean_area | ro m² |
| 8  | battery | ro % |
| 9  | suction | rw enum: closed, gentle, normal, strong, superStrong |
| 10 | cistern (acqua) | rw enum: closed, low, middle, high |
| 13 | seek? | da confermare (beep) |
| 15 | command_trans | selezione stanze: frame `0x14` (catturato via Frida) |
| 101-103, 120, 150-160 | canali AA-frame | comandi/report protocollo laser |
| 150 | personalized_cleaning | report lista stanze; nomi stanza su dp183 |
| 158 | comandi stazione | `AA 00 02 00 <sub> <ck>`: 01=svuota, 02=lava mop, 05=stop |
| 182 | dati mappa | binario, non-AA |
| 125 | is_charging | ro bool |
| 27, 45, 110, 122, 162, 165, 171-174 | da identificare | |

Documentazione completa e pubblicabile della mappa DP:
[`docs/lefant-m3-ultra-dps.md`](docs/lefant-m3-ultra-dps.md).
Come è stata ottenuta (metodo replicabile su altri robot Tuya OEM):
[`docs/reverse-engineering-method.md`](docs/reverse-engineering-method.md).

Schema di riferimento (famiglia M210 Pro Omni): `docs/dp_schema_m210_pro_omni.json`.

Per scoprire i DP reali del tuo robot:

1. `lefant dps` — vedi quali DP esistono davvero.
2. `lefant monitor` in un terminale, poi premi un comando nell'app Lefant
   (start, pausa, cambio aspirazione...) e osserva quali DP cambiano.
3. Se un comando usa un DP diverso dai default, correggilo:

   ```bash
   lefant config --set dps.suction=104
   ```

4. `lefant raw <dp> <valore>` per inviare comandi di test.

Gli id delle stanze sono specifici della mappa: il mapping `id → nome` viene
riportato su **dp183** a ogni salvataggio della mappa (osservalo con
`lefant monitor --all` mentre rinomini una stanza nell'app). La selezione
usa il frame `AA len 14 <passate> <n_stanze> <id...> <cksum>` su **dp15**,
preceduto da `dp2=true` + `dp1=false` e seguito da `dp4=CleanModeSectorbased`
— la stessa sequenza che `clean-rooms` invia automaticamente.

## Home Assistant (quando vorrai)

Con `device_id` + `local_key` + IP + versione hai già tutto il necessario:

- **Tuya Local** ([make-all/tuya-local](https://github.com/make-all/tuya-local),
  via HACS) oppure **LocalTuya** ([xZetsubou/hass-localtuya](https://github.com/xZetsubou/hass-localtuya),
  supporta protocollo 3.5).
- Il M3 Ultra non ha un profilo pronto: crea l'entità `vacuum` mappando i DP che
  scopri con `lefant dps`/`monitor` — i risultati sono il contributo che la
  community sta cercando.
- Ponte veloce senza HACS: uno script `shell_command` in HA che chiama
  `lefant.py start|dock|...`, oppure una piccola bridge MQTT futura.

## Note e limiti

- Solo Wi-Fi 2.4 GHz in fase di pairing; il controllo LAN funziona su qualunque rete.
- Un solo "canale" locale alla volta: se l'app Lefant è connessa al robot in
  locale, alcuni comandi CLI potrebbero richiedere un retry.
- La local key cambia a ogni re-pairing del robot.
- `config.json` e `devices.json` sono git-ignorati: contengono la key.
