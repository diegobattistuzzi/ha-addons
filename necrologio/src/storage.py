import json
import logging
import os

from config import DATA_DIR, SHARE_DIR

DATA_FILE = os.path.join(DATA_DIR, "obituaries.json")
SHARE_FILE = os.path.join(SHARE_DIR, "necrologi.json")


def load_json(path, fallback):
    try:
        with open(path, encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, type(fallback)) else fallback
    except FileNotFoundError:
        return fallback
    except (OSError, ValueError) as error:
        logging.error("[storage] Errore lettura %s: %s", path, error)
        return fallback


def save_json(path, value):
    """Scrittura atomica: un riavvio a metà non lascia file troncati."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = f"{path}.tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, separators=(",", ":"))
    os.replace(temp, path)


def read_data():
    return load_json(DATA_FILE, [])


def write_data(items):
    save_json(DATA_FILE, items)
    try:
        save_json(SHARE_FILE, items)
    except OSError as error:
        logging.warning("[storage] Impossibile scrivere %s: %s", SHARE_FILE, error)
