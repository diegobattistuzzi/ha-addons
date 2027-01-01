import json
import logging
import os

DATA_DIR = os.environ.get("NECRO_DATA_DIR", "/data")
SHARE_DIR = os.environ.get("NECRO_SHARE_DIR", "/share")

DEFAULT_CONFIG = {
    "scan_interval_minutes": 60,
    "sources": [],
    "adaptive_schedule": False,
    "max_items_per_source": 80,
    "save_images": True,
    "enable_ocr": False,
    "ocr_only_when_missing": True,
    "ocr_max_items_per_run": 20,
    "mqtt_enabled": False,
    "mqtt_url": "mqtt://core-mosquitto:1883",
    "mqtt_username": "",
    "mqtt_password": "",
    "mqtt_base_topic": "necrologi_zona_tv",
    "mqtt_discovery_prefix": "homeassistant",
    "enable_ai_extraction": False,
    "ai_agent_id": "",
    "ai_only_when_missing": True,
    "ai_max_items_per_run": 20,
    "ai_timeout_ms": 30000,
    "ha_api_url": "http://supervisor/core/api",
    "ha_access_token": "",
    "towns": ["Orsago", "Cordignano", "Godega", "San Fior"],
    "log_level": "info",
    "listen_port": 8099,
}


def load_config():
    path = os.path.join(DATA_DIR, "options.json")
    config = dict(DEFAULT_CONFIG)
    if not os.path.exists(path):
        return config
    try:
        with open(path, encoding="utf-8") as handle:
            config.update(json.load(handle))
    except (OSError, ValueError) as error:
        logging.error("[config] Errore lettura %s, uso default: %s", path, error)
        return dict(DEFAULT_CONFIG)
    if not isinstance(config.get("towns"), list) or not config["towns"]:
        config["towns"] = DEFAULT_CONFIG["towns"]
    return config
