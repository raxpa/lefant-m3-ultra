# Lefant — controllo locale da Mac

🇬🇧 [English version](README.md)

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

Due dipendenze: **`tinytuya`** — il cuore, usato da OGNI comando del CLI
per parlare Tuya in LAN. **`frida`** — opzionale, serve **solo** a
`lefant extract` (leggere la local_key dall'app nell'emulatore Android).
Se hai già la key, basta `pip install tinytuya`.

Alias comodo: `alias lefant="python3 ~/Documents/GitHub/Lefant/lefant.py"`

## Passo 1 — trova il robot in rete

```bash
python3 lefant.py scan
```

Mostra `device_id` (gwId), IP e versione protocollo Tuya di tutti i dispositivi
Tuya sulla LAN. **Non serve la local key.**

## Passo 2 — ottieni la local key

Il robot è abbinato all'app Lefant: la key non è accessibile da un normale progetto
Tuya IoT e l'app Lefant **non espone** uno scanner QR per "Link App Account".
Il metodo usato qui — **verificato su M3 Ultra** — estrae la key dall'app
stessa senza disaccoppiare il robot.

### Estrazione dall'app Lefant via emulatore Android + Frida — passo passo

Il robot **resta abbinato all'app Lefant**: installiamo la stessa app in un
emulatore Android sul Mac, facciamo login con il nostro account e leggiamo
la key dalla memoria dell'app con Frida. Guida completa anche in
[`docs/reverse-engineering-method.it.md`](docs/reverse-engineering-method.it.md).

**1. Toolchain** (serve solo `sdkmanager`, non Android Studio):

```bash
brew install --cask android-commandlinetools
brew install openjdk
```

**2. SDK locale dentro il progetto** (~2 GB, gitignored):

```bash
mkdir -p android/sdk/cmdline-tools
cp -R "$(brew --prefix)/share/android-commandlinetools/cmdline-tools/latest" \
      android/sdk/cmdline-tools/latest
export ANDROID_SDK_ROOT="$PWD/android/sdk"

"$ANDROID_SDK_ROOT/cmdline-tools/latest/bin/sdkmanager" \
    "platform-tools" "emulator" \
    "system-images;android-34;google_apis;arm64-v8a" \
    "platforms;android-34"
```

- `google_apis` e **non** `playstore`: serve `adb root`, impossibile sulle
  immagini Play Store.
- `arm64-v8a` = nativo su Apple Silicon; su Mac Intel usa `x86_64`.

**3. Crea e avvia l'emulatore:**

```bash
"$ANDROID_SDK_ROOT/cmdline-tools/latest/bin/avdmanager" \
    create avd -n lefant -d "pixel_6" \
    -k "system-images;android-34;google_apis;arm64-v8a"

./tools/emulator.sh &                 # finestra Android si apre
android/sdk/platform-tools/adb wait-for-device
android/sdk/platform-tools/adb root   # userdebug → ok
```

**4. Installa l'app ufficiale.** L'APK si scarica dalla fonte ufficiale
(il QR nel manuale del robot porta a `mobile.useerobot.com`; in alternativa
una copia dell'app già installata sul telefono via `adb pull` del suo APK
da un dispositivo Android reale):

```bash
android/sdk/platform-tools/adb install lefant.apk
```

**5. Nell'emulatore**: apri Lefant → **login con lo stesso account**
del telefono → apri la pagina del robot (serve che i dati del device siano
in memoria).

**6. Estrai la key:**

```bash
python3 lefant.py extract
```

L'estrattore installa e avvia `frida-server` sull'emulatore, attacca l'app
(`com.yunshi.robotlife`), enumera i bean device in memoria
(`DeviceBean`/`DeviceRespBean`) e salva `device_id` + `local_key` + IP in
`~/.config/lefant/config.json`. Fatto: `python3 lefant.py status` parla
subito col robot.

Problemi noti e soluzioni (app congelata dopo detach, timeout di
`script.load`, ecc.): vedi
[`docs/reverse-engineering-method.it.md`](docs/reverse-engineering-method.it.md) §5.

**7. (Bonus) Sniffare nuovi comandi dell'app.** Con l'app aperta
nell'emulatore:

```bash
python3 tools/sniff_dps.py          # aggancia publishDps/sendCommand
# poi premi un pulsante nell'app → stampa il payload DP esatto
```

È così che abbiamo scoperto la selezione stanze (frame `0x14` su dp15) e i
comandi stazione (dp158): i payload catturati si replicano identici in LAN
con `lefant raw <dp> <valore>`. Per i comandi osservabili in chiaro basta
invece `lefant monitor --all` in un terminale mentre premi i pulsanti
nell'app.

Ispirato a [hectorzin/Lefant-Home-Assistant-LocalTuya](https://github.com/hectorzin/Lefant-Home-Assistant-LocalTuya)
(validato su M210 Pro Omni; M3 Ultra non è nella lista testata ma il meccanismo
è generico sui `DeviceBean`).

### Config manuale

Se hai già i dati da un'altra fonte:

```bash
python3 lefant.py config --set device_id=XXX local_key=YYY ip=192.168.1.ZZ version=3.3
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
[`docs/lefant-m3-ultra-dps.it.md`](docs/lefant-m3-ultra-dps.it.md).
Come è stata ottenuta (metodo replicabile su altri robot Tuya OEM):
[`docs/reverse-engineering-method.it.md`](docs/reverse-engineering-method.it.md).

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

## Home Assistant

Integrazione verificata su HAOS via **shell_command** — guida completa in
[`docs/home-assistant.it.md`](docs/home-assistant.it.md), esempio di config in
[`homeassistant/lefant.yaml`](homeassistant/lefant.yaml).

Copi `lefant.py` + `config.json` + il pacchetto `tinytuya` vendored in
`/config/lefant/` e ogni comando CLI diventa un'azione HA
(`shell_command.lefant_*`), più sensori batteria/stato via `command_line`.

Scelta voluta rispetto alle integrazioni Tuya generiche: l'app Lefant
resta pienamente funzionante e i comandi della stazione (svuota
contenitore, lava mop) funzionano — non sono coperti dai profili
standard.

## Note e limiti

- Solo Wi-Fi 2.4 GHz in fase di pairing; il controllo LAN funziona su qualunque rete.
- Un solo "canale" locale alla volta: se l'app Lefant è connessa al robot in
  locale, alcuni comandi CLI potrebbero richiedere un retry.
- La local key cambia a ogni re-pairing del robot.
- `config.json` e `devices.json` sono git-ignorati: contengono la key.

## Sicurezza e privacy

- Le Local Key autenticano la comunicazione locale col dispositivo. Tienile private.
- Non pubblicare mai `devices.json` né committare le Local Key.
- Evita di pubblicare i Device ID privati senza necessità.
- Il progetto opera solo su un ambiente Android controllato dall'utente.
- Il login a Lefant lo fai tu manualmente; il progetto non raccoglie né trasmette credenziali.

## Note legali e disclaimer

Questo è un progetto community non ufficiale. Non è affiliato a Lefant, Tuya, ThingClips o Home Assistant. Lefant, Tuya, ThingClips e Home Assistant sono marchi dei rispettivi proprietari.

Il progetto è pensato per l'interoperabilità con dispositivi di proprietà dell'utente. Non vengono distribuiti APK Lefant, binari `frida-server` o altri binari proprietari.
