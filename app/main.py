import json
import logging
import os
import threading
import time

import paho.mqtt.client as mqtt
import yaml

from bms_reader import BmsReader

log = logging.getLogger("pace2mqtt")

# key -> (name, unit, device_class, state_class, icon)
SENSORS = {
    "voltage": ("Voltage", "mV", "voltage", "measurement", None),
    "current": ("Current", "A", "current", "measurement", None),
    "power": ("Power", "W", "power", "measurement", None),
    "soc": ("State of charge", "%", "battery", "measurement", None),
    "remaining_capacity": ("Remaining capacity", "Ah", None, "measurement", "mdi:battery-heart"),
    "total_capacity": ("Total capacity", "Ah", None, "measurement", "mdi:battery"),
    "cycles": ("Cycles", None, None, "total_increasing", "mdi:counter"),
    "cell_min": ("Cell min voltage", "mV", "voltage", "measurement", None),
    "cell_max": ("Cell max voltage", "mV", "voltage", "measurement", None),
    "cell_delta": ("Cell delta", "mV", "voltage", "measurement", None),
    "alarm_count": ("Active alarms", None, None, "measurement", "mdi:alert-circle-outline"),
    "status_flags": ("Status flags (hex)", None, None, None, "mdi:flag"),
    "analog_extra": ("Analog extra bytes (hex)", None, None, None, "mdi:flag"),
}

# Decimals HA should show; without this HA rounds e.g. 3.321 V to "3 V"
PRECISION = {"current": 2, "power": 0, "soc": 1,
             "remaining_capacity": 2, "total_capacity": 2, "cycles": 0}

MV_KEYS = ("voltage", "cell_min", "cell_max", "cell_delta")


def is_mv(key: str) -> bool:
    return key in MV_KEYS or key.startswith("cell_")


def slug(name: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in name.lower())


def discovery(prefix: str, base: str, name: str, extra: list) -> list:
    dev = {"identifiers": [f"pace_bms_{slug(name)}"], "name": f"PACE BMS {name}", "manufacturer": "PACE"}
    items = [(k, *v) for k, v in SENSORS.items()] + extra
    out = []
    for key, label, unit, dclass, sclass, icon in items:
        uid = f"pace_{slug(name)}_{key}"
        cfg = {
            "name": label,
            "unique_id": uid,
            "state_topic": f"{base}/state",
            "value_template": f"{{{{ value_json.{key} }}}}",
            "availability_topic": f"{base}/availability",
            "device": dev,
        }
        if unit:
            cfg["unit_of_measurement"] = unit
        if dclass:
            cfg["device_class"] = dclass
        if sclass:
            cfg["state_class"] = sclass
        if icon:
            cfg["icon"] = icon
        if is_mv(key):
            cfg["suggested_display_precision"] = 0
        elif key in PRECISION:
            cfg["suggested_display_precision"] = PRECISION[key]
        elif key.startswith("temp_"):
            cfg["suggested_display_precision"] = 1
        out.append((f"{prefix}/sensor/{uid}/config", json.dumps(cfg)))
    return out


def extra_sensors(sample: dict) -> list:
    extra = []
    for i in range(len(sample["cell_voltages"])):
        extra.append((f"cell_{i + 1}", f"Cell {i + 1} voltage", "mV", "voltage", "measurement", None))
    for i in range(len(sample["temperatures"])):
        extra.append((f"temp_{i + 1}", f"Temperature {i + 1}", "°C", "temperature", "measurement", None))
    return extra


def flatten(data: dict) -> dict:
    out = {k: v for k, v in data.items() if not isinstance(v, list)}
    for i, v in enumerate(data["cell_voltages"]):
        out[f"cell_{i + 1}"] = v
    for i, v in enumerate(data["temperatures"]):
        out[f"temp_{i + 1}"] = v
    for k in list(out):
        if is_mv(k) and out[k] is not None:
            out[k] = round(out[k] * 1000)
    return out


def worker(client, cfg, bat, stop):
    reader = BmsReader(bat["name"], bat["device"], bat.get("baud", 9600), bat.get("address", 2))
    base = f"{cfg['mqtt'].get('base_topic', 'pace_bms')}/{slug(bat['name'])}"
    prefix = cfg["mqtt"].get("discovery_prefix", "homeassistant")
    interval = cfg.get("poll_interval", 10)
    published = False
    online = False
    last_flags = None
    while not stop.is_set():
        try:
            data = reader.read()
            seen = (data.get("status_flags"), data.get("analog_extra"))
            if seen != last_flags:
                log.info("%s: status_flags=%s analog_extra=%s cells_mV=%s", bat["name"], seen[0], seen[1],
                         [round(v * 1000) for v in data["cell_voltages"]])
                last_flags = seen
            if not published:
                for topic, payload in discovery(prefix, base, bat["name"], extra_sensors(data)):
                    client.publish(topic, payload, retain=True)
                published = True
            client.publish(f"{base}/state", json.dumps(flatten(data)))
            if not online:
                client.publish(f"{base}/availability", "online", retain=True)
                online = True
        except Exception as exc:
            log.warning("%s: read failed: %s", bat["name"], exc)
            if online or not published:
                client.publish(f"{base}/availability", "offline", retain=True)
            online = False
        stop.wait(interval)
    reader.close()


def main():
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    with open(os.environ.get("CONFIG", "/config/config.yml")) as f:
        cfg = yaml.safe_load(f)
    m = cfg["mqtt"]
    host = os.environ.get("MQTT_HOST", m.get("host", "192.168.1.86"))
    port = int(os.environ.get("MQTT_PORT", m.get("port", 1883)))
    user = os.environ.get("MQTT_USER", m.get("username"))
    pw = os.environ.get("MQTT_PASSWORD", m.get("password"))

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if user:
        client.username_pw_set(user, pw)
    client.reconnect_delay_set(1, 30)
    client.connect_async(host, port, keepalive=60)
    client.loop_start()

    stop = threading.Event()
    threads = [threading.Thread(target=worker, args=(client, cfg, b, stop), daemon=True) for b in cfg["batteries"]]
    for t in threads:
        t.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    stop.set()
    for t in threads:
        t.join(timeout=5)
    client.loop_stop()


if __name__ == "__main__":
    main()
