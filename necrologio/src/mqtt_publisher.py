import json
import logging
import random
import re
import threading
from urllib.parse import urlparse

import paho.mqtt.client as paho

from sources import SOURCES

_client = None
_connected = threading.Event()
_discovery_published = False

TOWN_FIELDS = (
    "id full_name nome cognome paese data_funerale ora_funerale luogo_funerale source source_id obituary_url "
    "foto_api_url foto"
).split()


def slugify(value):
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").lower()).strip("_")[:80]


def _base_topic(config):
    return (config.get("mqtt_base_topic") or "necrologi_zona_tv").rstrip("/")


def _publish(topic, payload, retain):
    if not _client or not _connected.is_set():
        logging.warning("[mqtt] publish ignorato: non connesso (topic: %s)", topic)
        return
    value = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    _client.publish(topic, value, qos=0, retain=retain)


def init_mqtt(config, on_ready=None):
    global _client
    if not config.get("mqtt_enabled"):
        logging.info("[mqtt] Disabilitato (mqtt_enabled=false)")
        return

    url = urlparse(config.get("mqtt_url") or "mqtt://core-mosquitto:1883")
    base = _base_topic(config)
    kwargs = {"client_id": f"necrologi_zona_tv_{random.getrandbits(32):08x}"}
    if hasattr(paho, "CallbackAPIVersion"):  # paho-mqtt 2.x
        kwargs["callback_api_version"] = paho.CallbackAPIVersion.VERSION1
    _client = paho.Client(**kwargs)

    if config.get("mqtt_username"):
        _client.username_pw_set(config["mqtt_username"], config.get("mqtt_password") or None)
    if url.scheme == "mqtts":
        _client.tls_set()
    _client.will_set(f"{base}/status", "offline", retain=True)

    def on_connect(client, userdata, flags, code):
        if code != 0:
            logging.error("[mqtt] Connessione rifiutata: %s", code)
            return
        _connected.set()
        logging.info("[mqtt] Connesso")
        _publish(f"{base}/status", "online", True)
        if on_ready:
            on_ready()

    def on_disconnect(client, userdata, code):
        _connected.clear()
        logging.warning("[mqtt] Connessione chiusa")

    _client.on_connect = on_connect
    _client.on_disconnect = on_disconnect
    _client.reconnect_delay_set(5, 60)
    _client.connect_async(url.hostname, url.port or (8883 if url.scheme == "mqtts" else 1883))
    _client.loop_start()
    _connected.wait(10)


def _latest(current, candidate):
    return candidate if candidate and (not current or candidate > current) else current


def build_summary(items, updated_at):
    visible = [i for i in items if not i.get("hidden_old")]
    summary = {
        "count": len(visible),
        "updated_at": updated_at,
        "by_source": {},
        "by_source_details": {},
        "by_town": {},
        "by_town_details": {},
        "latest_downloaded_at": None,
    }
    for item in visible:
        source_id = item.get("source_id") or "sconosciuta"
        town = item.get("paese") or "Non specificato"
        downloaded = item.get("downloaded_at") or item.get("scraped_at")

        summary["by_source"][source_id] = summary["by_source"].get(source_id, 0) + 1
        summary["by_town"][town] = summary["by_town"].get(town, 0) + 1
        by_source = summary["by_source_details"].setdefault(
            source_id,
            {
                "count": 0,
                "label": item.get("source") or source_id,
                "url": item.get("source_url") or item.get("obituary_url") or "",
                "latest_downloaded_at": None,
            },
        )
        by_town = summary["by_town_details"].setdefault(town, {"count": 0, "latest_downloaded_at": None, "items": []})
        by_town["items"].append({**{f: item.get(f) for f in TOWN_FIELDS}, "downloaded_at": downloaded})
        for target in (by_source, by_town):
            target["count"] += 1
            target["latest_downloaded_at"] = _latest(target["latest_downloaded_at"], downloaded)
        summary["latest_downloaded_at"] = _latest(summary["latest_downloaded_at"], downloaded)
    return summary


def _publish_discovery(config):
    global _discovery_published
    if _discovery_published or not _connected.is_set():
        return

    prefix = (config.get("mqtt_discovery_prefix") or "homeassistant").rstrip("/")
    base = _base_topic(config)
    device = {
        "identifiers": ["necrologi_zona_tv"],
        "name": "Necrologi Zona TV",
        "manufacturer": "Custom Add-on",
        "model": "Necrologi Scraper",
    }
    sensors = []

    def add(sensor_id, name, template, icon, unit=None, attributes_topic=None):
        payload = {
            "name": name,
            "unique_id": f"necrologi_zona_tv_{sensor_id}",
            "state_topic": f"{base}/summary",
            "value_template": template,
            "icon": icon,
            "device": device,
        }
        if unit:
            payload["unit_of_measurement"] = unit
        if attributes_topic:
            payload["json_attributes_topic"] = attributes_topic
        sensors.append((sensor_id, payload))

    add("total", "Necrologi Totale", "{{ value_json.count }}", "mdi:cross", "annunci")
    add("updated_at", "Necrologi Ultimo Aggiornamento", "{{ value_json.updated_at }}", "mdi:clock-outline")
    add(
        "latest_downloaded_at",
        "Necrologi Ultimo Scaricamento",
        "{{ value_json.latest_downloaded_at }}",
        "mdi:download-clock-outline",
    )
    for source in SOURCES:
        sid = source["id"]
        add(f"source_{slugify(sid)}", f"Necrologi {source['label']}", f"{{{{ value_json.by_source.{sid} | default(0) }}}}", "mdi:web", "annunci")
        add(
            f"source_{slugify(sid)}_last_download",
            f"Necrologi {source['label']} ultimo scaricamento",
            f"{{{{ value_json.by_source_details.{sid}.latest_downloaded_at | default('') }}}}",
            "mdi:download-clock-outline",
        )
    for town in config["towns"]:
        add(
            f"town_{slugify(town)}",
            f"Necrologi {town}",
            f"{{{{ value_json.by_town['{town}'] | default(0) }}}}",
            "mdi:map-marker",
            "annunci",
            f"{base}/town/{slugify(town)}",
        )

    for sensor_id, payload in sensors:
        _publish(f"{prefix}/sensor/necrologi_zona_tv/{sensor_id}/config", payload, True)
    logging.info("[mqtt] Discovery pubblicata: %d sensori", len(sensors))
    _discovery_published = True


def publish_update(config, items, updated_at, new_items):
    if not config.get("mqtt_enabled") or not _client or not _connected.is_set():
        return
    base = _base_topic(config)
    summary = build_summary(items, updated_at)
    _publish_discovery(config)
    _publish(f"{base}/summary", summary, True)

    for town in config["towns"]:
        details = summary["by_town_details"].get(town, {"count": 0, "latest_downloaded_at": None, "items": []})
        _publish(f"{base}/town/{slugify(town)}", {"town": town, "updated_at": updated_at, **details}, True)

    if new_items:
        logging.info("[mqtt] Pubblicazione %d nuovi necrologi", len(new_items))
        _publish(f"{base}/new", {"count": len(new_items), "updated_at": updated_at, "items": new_items}, False)
