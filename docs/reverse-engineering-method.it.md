# Come è stato reverse-engineered il Lefant M3 Ultra (metodo)

🇬🇧 [English version](reverse-engineering-method.md)

Metodologia riproducibile usata per ottenere il controllo locale di un
robot aspirapolvere Tuya OEM **senza disaccoppiarlo dall'app del
produttore**. Funziona anche per altri modelli Lefant e altre app OEM
Tuya. Non serve alcun dato personale oltre alle proprie credenziali
dell'account.

Tutto il flusso è stato fatto **su macOS (Apple Silicon)** — ogni passo
include i comandi concreti per Mac. Un Mac Intel funziona ugualmente: basta
scegliere la system image `x86_64` invece di `arm64-v8a` (girerà emulata,
più lenta ma funzionale).

## 1. Identificare il dispositivo in LAN

I dispositivi Tuya trasmettono in broadcast il loro `gwId` (= device_id) e
la versione del protocollo via UDP. Una scansione trova IP + id +
versione:

```bash
pip install tinytuya
python3 -c "import tinytuya; print(tinytuya.deviceScan())"
```

Il robot ha risposto con protocollo **3.3** — la variante più semplice
(niente negoziazione session key come la 3.4/3.5). Il `gwId` è visibile
anche nell'app del produttore come "numero di serie" nella pagina info del
dispositivo, quindi non serve sniffing.

## 2. Estrarre la `local_key` — emulatore Android + Frida su macOS

La local key non è visibile nell'app e non è ottenibile da un progetto
Tuya IoT finché il dispositivo resta abbinato all'app OEM. Il trucco:
eseguire l'app dentro un emulatore che controlliamo, fare login con lo
stesso account e leggere la key dalla memoria dell'app con Frida.

### 2.1 Toolchain (niente Android Studio, ~2 GB)

```bash
brew install --cask android-commandlinetools   # sdkmanager + avdmanager
brew install openjdk                           # sdkmanager richiede Java
```

Crea un SDK locale nel progetto e installa i componenti:

```bash
mkdir -p android/sdk/cmdline-tools
# sdkmanager pretende il layout <sdk>/cmdline-tools/latest:
cp -R "$(brew --prefix)/share/android-commandlinetools/cmdline-tools/latest" \
      android/sdk/cmdline-tools/latest

export ANDROID_SDK_ROOT="$PWD/android/sdk"
SDKM="$ANDROID_SDK_ROOT/cmdline-tools/latest/bin/sdkmanager"

"$SDKM" "platform-tools" "emulator" \
        "system-images;android-34;google_apis;arm64-v8a" \
        "platforms;android-34"
```

Scelte chiave:

- **`google_apis`, NON `playstore`**: le immagini Play Store sono build di
  produzione dove `adb root` viene rifiutato. Le immagini Google APIs sono
  userdebug → `adb root` funziona, indispensabile per frida-server.
- **`arm64-v8a` su Apple Silicon**: l'immagine gira nativa (veloce). Su
  Intel usa `x86_64`.
- `platforms;android-34` sembra ridondante ma `avdmanager` rifiuta di
  creare l'AVD senza.

### 2.2 Creare e avviare l'AVD

```bash
"$ANDROID_SDK_ROOT/cmdline-tools/latest/bin/avdmanager" \
    create avd -n lefant -d "pixel_6" \
    -k "system-images;android-34;google_apis;arm64-v8a"

"$ANDROID_SDK_ROOT/emulator/emulator" -avd lefant -writable-system \
    -no-snapshot-save -netdelay none -netspeed full &
adb wait-for-device
adb root          # immagine userdebug → OK
```

### 2.3 Installare l'app del produttore e frida-server

Scarica l'**APK ufficiale** — il QR del manuale dell'app punta
all'endpoint di download del produttore (`mobile.useerobot.com`), più
sicuro dei mirror:

```bash
adb install lefant.apk
```

frida-server deve corrispondere alla versione Python di Frida e all'ABI
del dispositivo:

```bash
pip install frida          # annota la versione, es. 17.31.x
curl -L -o fs.xz "https://github.com/frida/frida/releases/download/<ver>/frida-server-<ver>-android-arm64.xz"
xz -d fs.xz && mv fs frida-server
adb root
adb push frida-server /data/local/tmp/
adb shell "chmod 755 /data/local/tmp/frida-server"
adb shell "setsid /data/local/tmp/frida-server >/dev/null 2>&1 < /dev/null &"
```

### 2.4 Login, poi leggi i bean

Fai login nell'emulatore con lo **stesso account** dell'app sul telefono —
il robot resta abbinato e continua a funzionare ovunque. Apri la lista
dispositivi / la pagina del robot così gli oggetti device sono caricati in
memoria.

L'agent Frida enumera gli oggetti bean dei dispositivi nell'heap dell'app:
`com.thingclips.smart.sdk.bean.DeviceBean` sulle versioni SDK più vecchie,
`DeviceRespBean` sulla nostra — e legge `devId`, `localKey`, `mac`,
`productId` da ogni istanza (vedi `tools/devicebean_agent.ts`).

Per gli agent TypeScript, `frida.Compiler` richiede `frida-java-bridge` in
locale:

```bash
cd tools && npm install frida-java-bridge
```

(Se `npm install` fallisce con `EBADF`, scaricare il tarball del pacchetto
da registry.npmjs.org e scompattarlo in `tools/node_modules/` funziona.)

## 3. Mappare i datapoint — monitor DP passivo

`tinytuya` mantiene una connessione persistente sulla TCP 6668. Mentre è
in ascolto, premi i pulsanti nell'app del produttore (emulatore o
telefono — stesso risultato) e osserva i DP riportati:

```bash
lefant monitor --all
```

Due dettagli critici:

- **`--all`, non solo i diff.** Alcuni comandi riscrivono un DP col suo
  valore *attuale* — invisibili in un diff puro.
- **Alcuni DP sono write-only** (`dp2`/`dp3` non compaiono mai nei
  report), quindi l'assenza dal flusso di report non significa assenza del
  DP.

Questo da solo ha rivelato: start/pausa/ripresa/dock, i modi, gli enum
aspirazione/acqua, batteria/tempo/area, fault, tutti i valori di `dp5` e i
canali AA-frame.

> Solo **una** connessione locale Tuya alla volta è accettata — chiudi il
> monitor prima di inviare comandi di test.

## 4. Catturare i comandi cloud-only — hook Frida su `publishDps`

La selezione stanze e i comandi della stazione non producono **alcun
traffico LAN osservabile** — l'app li manda sul canale cloud. La soluzione
è agganciare il percorso di comando dell'app stessa
(`tools/hook_publish.ts` + `tools/sniff_dps.py`):

- Hook su tutti gli overload `publishDps*`/`sendCommand`/`sendDps*` nelle
  classi `com.thingclips.*` / `com.yunshi.*`.
- Enumera prima solo i **nomi** delle classi e fai `Java.use()` solo sulle
  poche centinaia plausibili — `Java.use` su ogni classe caricata richiede
  minuti.
- Ogni chiamata stampa il JSON DP esatto che l'app pubblica, es.
  `{"15": "qgAEFAEBBhw="}` → decode base64 → `AA 00 04 14 01 01 06 1C`.

Replicando i payload catturati sul canale DP in LAN (`set_value`) si
riproduce il comportamento 1:1 — il robot accetta le stesse scritture in
locale.

## 5. Trappole pratiche (tutte incontrate su macOS)

- Un **detach sporco di Frida** (client ucciso, timeout di load) lascia
  l'app congelata — gli attach successivi vanno in timeout su
  `script.load()`. Soluzione: `adb shell am force-stop <pkg>` + riavvio,
  poi attacca **una** volta con una sessione pulita. Se ancora fallisce,
  riavvia emulatore e frida-server.
- Rinvia il lavoro pesante dell'agent con `setTimeout` così
  `script.load()` ritorna prima che il thread della VM Java esegua i tuoi
  hook — altrimenti load() stesso va in timeout mentre il thread VM è
  occupato.
- `Java.perform` richiede `frida-java-bridge`; uno script JS puro ottiene
  `ReferenceError: 'Java' is not defined`. Compila gli agent TS con
  `frida.Compiler`, o includi il bridge nel bundle.
- `pidof <pkg>` cambia a ogni force-stop — rileggilo sempre.
- La deduplica conta due volte: il robot ignora una scrittura identica
  all'ultimo valore noto, e un monitor ingenuo la nasconde.
- Frame di report ≠ frame di comando: vivono sullo stesso DP, ma solo la
  forma di comando (`AA 00 02 …`) viene accettata.
- L'app può congelarsi al login o a caso mentre è instrumentata —
  riavviare l'emulatore (non solo l'app) l'ha sempre risolto.
