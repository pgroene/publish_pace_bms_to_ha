# PACE BMS -> MQTT -> Home Assistant

Docker container for the Rock64 that polls 3 PACE BMS batteries (RS232 via USB serial adapters, one per battery) every 10 s and publishes to MQTT with Home Assistant auto-discovery. Each battery appears as its own HA device.

## Setup
1. Plug in the adapters. Find stable names: `ls -l /dev/serial/by-path/` (cheap CH340 adapters share one by-id name, so by-path is used) and use those paths in `config.yml` and in `docker-compose.yml` (`devices:`) instead of `/dev/ttyUSBx`. The defaults match the Rock64's three USB ports.
2. Edit `config.yml` (broker defaults to `192.168.1.86:1883`). If Mosquitto requires auth, set `MQTT_USER`/`MQTT_PASSWORD` in `docker-compose.yml`.
3. Probe one battery first: `docker compose run --rm pace2mqtt python probe.py <device> 1 (or "scan")`
4. `docker compose up -d --build` and check `docker compose logs -f`.

Notes:
- Adapters must be USB-RS232 (not RS485). PACE console port is typically 9600 8N1; `address` is 1 on the tested pack; other addresses return empty (all-zero) frames, so use `probe.py <device> scan` if values are zero.
- The analog-value layout is implemented from the PACE v25 protocol and unit-tested only on synthetic frames. Verify against real batteries with the probe; cell/temperature counts are auto-detected.
- Alarm/status flags are not yet exposed.
- Topics: `pace_bms/<name>/state`, `pace_bms/<name>/availability`; discovery under `homeassistant/`.
- Tests: `python tests/...` functions are plain asserts (`pytest tests`).

## Dashboard
`dashboard/pace_bms_dashboard.yaml` is a complete HA dashboard (built-in cards only, masonry layout) with, per battery: pack voltage and SOC gauges, min/max cell and delta tiles, current/power/remaining, all 16 cell voltages and auto-scaling graphs. To use it: Settings -> Dashboards -> Add dashboard (new, empty) -> open it -> pencil -> three dots -> Raw configuration editor, select everything and paste the file's contents. `pace_bms_view.yaml` is the same single view, for pasting under `views:` of an existing dashboard.

It assumes entity IDs like `sensor.pace_bms_battery_1_cell_1_voltage`. If your IDs differ, check Settings -> Entities and search/replace the prefix in the file. Sensors must be enabled first.
