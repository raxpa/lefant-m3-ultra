# Home Assistant integration — Lefant M3 Ultra

Two integration levels. **A** works today with zero dependencies;
**B** is the "proper" path for a native `vacuum` entity (work in progress
with the tuya-local community — see `docs/lefant-m3-ultra-dps.md`).

## A. `shell_command` (works today, no HACS)

Runs `lefant.py` inside the Home Assistant container — every CLI command
becomes an HA action.

### Requirements

- Home Assistant (any install type; tested on HAOS)
- Access to the `/config` folder (Samba add-on, SSH, or File editor)
- `lefant.py`, your `config.json` (device_id + local_key + ip), and the
  **vendored tinytuya package** — no `pip install` needed inside the HA
  container because `import tinytuya` resolves the bundled copy.

### Setup

1. Copy into `/config/lefant/`:

   ```
   /config/lefant/lefant.py
   /config/lefant/config.json        # device_id, local_key, ip, version
   /config/lefant/tinytuya/          # the package dir, vendored
   ```

2. Add to `configuration.yaml` — commands in your existing
   `shell_command:` block (or the `homeassistant/lefant.yaml` package from
   this repo), plus sensors:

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
     # …repeat for your own rooms (names or numeric ids)

   command_line:
     - sensor:
         name: "Lefant Batteria"
         unique_id: lefant_battery
         command: "LEFANT_CONFIG=/config/lefant/config.json python3 /config/lefant/lefant.py dps"
         value_template: "{{ value_json['8'] }}"   # dp8 = battery %
         unit_of_measurement: "%"
         device_class: battery
         scan_interval: 300
     - sensor:
         name: "Lefant Stato"
         unique_id: lefant_state
         command: "LEFANT_CONFIG=/config/lefant/config.json python3 /config/lefant/lefant.py dps"
         value_template: "{{ value_json['5'] }}"   # dp5 = status
         json_attributes: ["6", "7", "9", "10"]    # time, m², suction, water
         scan_interval: 300
   ```

3. Developer tools → YAML → **Check configuration** → **Restart**.
4. Test: Developer tools → **Actions** → `shell_command.lefant_locate`
   → the robot beeps.

### Dashboard card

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

In automations just call e.g. `shell_command.lefant_clean_soggiorno`.

### Security note

`/config/lefant/config.json` contains the **local_key** — keep it out of
git and out of HA backups shared publicly.

## B. `tuya-local` (native vacuum entity)

Not released yet — no device config exists for this model. The verified
DP map (`docs/lefant-m3-ultra-dps.md`) contains everything needed to write
one; it is being upstreamed to
[make-all/tuya-local](https://github.com/make-all/tuya-local). Once a
config lands, the same `device_id` + `local_key` + IP are all that is
needed — no HACS hacks required.

## What is NOT integrated (yet)

- **Live map**: the binary stream on dp182 is a proprietary Yunshi/Lefant
  format, undecoded. Room ids ↔ names come from dp183.
- **Zone/point cleaning**: the app sends coordinates over a cloud-only
  channel; not reproducible locally so far. Room cleaning works.
