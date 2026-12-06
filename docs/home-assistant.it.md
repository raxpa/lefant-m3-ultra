# Integrazione Home Assistant — Lefant M3 Ultra

🇬🇧 [English version](home-assistant.md)

L'integrazione usa **`shell_command`** che chiama `lefant.py` — un
percorso completamente locale scelto al posto delle integrazioni Tuya
generiche per due motivi:

1. **L'app ufficiale Lefant continua a funzionare** — mappa, nomi delle
   stanze, aggiornamenti firmware e funzioni cloud restano intatti mentre
   HA controlla il robot.
2. **Copertura completa delle funzioni** — i comandi della stazione
   (svuota contenitore, lava mop) sono frame AA custom che le integrazioni
   Tuya generiche non modellano; il nostro CLI invia esattamente i frame
   che manda l'app nativa.

## `shell_command` (niente HACS)

Esegue `lefant.py` dentro il container di Home Assistant — ogni comando
CLI diventa un'azione HA.

### Requisiti

- Home Assistant (qualunque tipo di installazione; testato su HAOS)
- Accesso alla cartella `/config` (add-on Samba, SSH, o File editor)
- `lefant.py`, il tuo `config.json` (device_id + local_key + ip) e il
  **pacchetto tinytuya vendored** — niente `pip install` dentro il
  container HA perché `import tinytuya` risolve la copia inclusa.

### Setup

1. Copia in `/config/lefant/`:

   ```
   /config/lefant/lefant.py
   /config/lefant/config.json        # device_id, local_key, ip, version
   /config/lefant/tinytuya/          # la cartella del pacchetto, vendored
   ```

2. Aggiungi a `configuration.yaml` — i comandi nel tuo blocco
   `shell_command:` esistente (oppure il package
   `homeassistant/lefant.yaml` di questa repo), più i sensori:

   ```yaml
   shell_command:
     lefant_start: "LEFANT_CONFIG=/config/lefant/config.json python3 /config/lefant/lefant.py start"
     lefant_pause: "LEFANT_CONFIG=/config/lefant/config.json python3 /config/lefant/lefant.py pause"
     lefant_dock: "LEFANT_CONFIG=/config/lefant/config.json python3 /config/lefant/lefant.py dock"
     lefant_locate: "LEFANT_CONFIG=/config/lefant/config.json python3 /config/lefant/lefant.py locate"
     lefant_station_empty: "LEFANT_CONFIG=/config/lefant/config.json python3 /config/lefant/lefant.py station empty"
     lefant_station_wash: "LEFANT_CONFIG=/config/lefant/config.json python3 /config/lefant/lefant.py station wash"
     lefant_station_stop: "LEFANT_CONFIG=/config/lefant/config.json python3 /config/lefant/lefant.py station stop"
     lefant_clean_cucina: "LEFANT_CONFIG=/config/lefant/config.json python3 /config/lefant/lefant.py clean-rooms cucina"
     # …ripeti per le tue stanze (nomi o id numerici)

   command_line:
     - sensor:
         name: "Lefant Batteria"
         unique_id: lefant_battery
         command: "LEFANT_CONFIG=/config/lefant/config.json python3 /config/lefant/lefant.py dps"
         value_template: "{{ value_json['8'] }}"   # dp8 = batteria %
         unit_of_measurement: "%"
         device_class: battery
         scan_interval: 300
     - sensor:
         name: "Lefant Stato"
         unique_id: lefant_state
         command: "LEFANT_CONFIG=/config/lefant/config.json python3 /config/lefant/lefant.py dps"
         value_template: "{{ value_json['5'] }}"   # dp5 = stato
         json_attributes: ["6", "7", "9", "10"]    # tempo, m², aspirazione, acqua
         scan_interval: 300
   ```

3. Strumenti per sviluppatori → YAML → **Controlla la configurazione** →
   **Riavvia**.
4. Test: Strumenti per sviluppatori → **Azioni** →
   `shell_command.lefant_locate` → il robot suona.

### Card dashboard

```yaml
type: entities
title: Aspirapolvere
entities:
  - entity: sensor.lefant_batteria
    name: Batteria
  - entity: sensor.lefant_stato
    name: Stato
  - type: button
    name: Avvia pulizia
    action_name: ▶
    tap_action:
      action: call-service
      service: shell_command.lefant_start
  - type: button
    name: Pausa
    action_name: ⏸
    tap_action:
      action: call-service
      service: shell_command.lefant_pause
  - type: button
    name: Torna alla base
    action_name: ⌂
    tap_action:
      action: call-service
      service: shell_command.lefant_dock
  - type: divider
  - type: button
    name: Pulisci cucina
    tap_action:
      action: call-service
      service: shell_command.lefant_clean_cucina
  - type: button
    name: Pulisci soggiorno
    tap_action:
      action: call-service
      service: shell_command.lefant_clean_soggiorno
  - type: button
    name: Pulisci camera da letto
    tap_action:
      action: call-service
      service: shell_command.lefant_clean_camera
  - type: divider
  - type: button
    name: Lava mop
    action_name: 🧽
    tap_action:
      action: call-service
      service: shell_command.lefant_station_wash
  - type: button
    name: Svuota contenitore
    action_name: 🗑
    tap_action:
      action: call-service
      service: shell_command.lefant_station_empty
  - type: button
    name: Interrompi stazione
    tap_action:
      action: call-service
      service: shell_command.lefant_station_stop
```

Nelle automazioni basta chiamare es. `shell_command.lefant_clean_soggiorno`.

### Nota di sicurezza

`/config/lefant/config.json` contiene la **local_key** — tienila fuori da
git e dai backup HA condivisi pubblicamente.

## Cosa NON è integrato (ancora)

- **Mappa live**: il flusso binario su dp182 è un formato proprietario
  Yunshi/Lefant, non decodificato. Gli id stanza ↔ nomi arrivano da dp183.
- **Pulizia a zona/punto**: l'app manda le coordinate su un canale
  cloud-only; non riproducibile in locale per ora. La pulizia per stanza
  funziona.
