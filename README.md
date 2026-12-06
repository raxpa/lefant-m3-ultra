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

Il robot **resta abbinato all'app Lefant**. Serve un emulatore Android su cui
girare l'app Lefant con Frida che legge i `DeviceBean` in memoria.

1. Installa Android Studio → crea un AVD con immagine **"Google APIs"**
   (**non** "Play Store", altrimenti `adb root` non funziona e frida-server
   non può girare). Su Apple Silicon scegli un'immagine arm64.
2. Avvia l'emulatore, scarica l'APK di Lefant (es. APKMirror) e installalo:
   `adb install lefant.apk`
3. Nell'emulatore: login Lefant, apri la schermata con la lista dei dispositivi.
4. Dal Mac:

   ```bash
   python3 lefant.py extract            # o: python3 tools/extract_keys.py
   ```

   Lo script trova adb/emulatore, scarica il frida-server giusto per la tua
   versione di frida e l'ABI dell'emulatore, lo avvia, attacca l'app e salva
   tutto in `~/.config/lefant/config.json`.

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
lefant monitor         # watch dei DP in tempo reale (apri l'app e guarda cosa cambia)
lefant start           # avvia pulizia
lefant pause / stop    # pausa
lefant dock            # ritorno alla base
lefant locate          # il robot suona
lefant fan strong      # aspirazione (quiet/normal/strong/max — dipende dal modello)
lefant water middle    # livello acqua mocio
lefant clean-rooms 5 7 --passes 2   # pulizia stanze 5 e 7, due passaggi
lefant raw 9 strong    # invia un DP arbitrario (per sperimentare)
lefant config          # mostra config (key mascherata)
```

## L'M3 Ultra non è documentato: mappare i DP

Lo schema dei datapoint del M3 Ultra non è noto alla community. Il file usa i
default Tuya "lidar vacuum" (`power=1, power_go=2, mode=3, status=5, battery=6,
suction=9, cistern=10, seek=13, command_trans=15, ...`).

Per scoprire i DP reali del tuo robot:

1. `lefant dps` — vedi quali DP esistono davvero.
2. `lefant monitor` in un terminale, poi premi un comando nell'app Lefant
   (start, pausa, cambio aspirazione...) e osserva quali DP cambiano.
3. Se un comando usa un DP diverso dai default, correggilo:

   ```bash
   lefant config --set dps.suction=104
   ```

4. `lefant raw <dp> <valore>` per inviare comandi di test.

Gli id delle stanze per `clean-rooms` si trovano di solito in un DP tipo
`personalized_cleaning` (visibile con `dps`): gli id sono uno per stanza in ordine.
La pulizia stanze usa il frame Tuya laser-robot `AA len 14 passes n_rooms ids... cksum`
sul DP `command_trans`.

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
