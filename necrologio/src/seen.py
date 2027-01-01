"""Memoria degli annunci scartati, per non riscaricarli e non rifare l'OCR a ogni scansione."""
import hashlib
import json
import logging
import os
import time

from config import DATA_DIR
from storage import load_json, save_json

SEEN_FILE = os.path.join(DATA_DIR, "seen.json")
# Dopo questo periodo un annuncio scartato viene ricontrollato (il sito può averlo corretto).
TTL_SECONDS = 7 * 24 * 3600
# Da incrementare quando cambiano le regole di estrazione.
RULES_VERSION = 2

_cache = None
_dirty = False


def _load():
    global _cache
    if _cache is None:
        _cache = load_json(SEEN_FILE, {})
    return _cache


def signature(options):
    relevant = [RULES_VERSION, sorted(options.get("towns", [])), bool(options.get("enable_ocr"))]
    return hashlib.sha1(json.dumps(relevant).encode()).hexdigest()[:12]


def is_rejected(entry_id, sig):
    record = _load().get(entry_id)
    return bool(record and record.get("sig") == sig and time.time() - record.get("ts", 0) < TTL_SECONDS)


def mark_rejected(entry_id, sig):
    global _dirty
    _load()[entry_id] = {"sig": sig, "ts": int(time.time())}
    _dirty = True


def forget_source(source_id):
    global _dirty
    cache = _load()
    for key in [k for k in cache if k.startswith(f"{source_id}:")]:
        del cache[key]
        _dirty = True
    save()


def clear():
    global _dirty
    _load().clear()
    _dirty = True
    save()


def save():
    global _dirty
    cache = _load()
    limit = time.time() - TTL_SECONDS
    for key in [k for k, v in cache.items() if v.get("ts", 0) < limit]:
        del cache[key]
        _dirty = True
    if not _dirty:
        return
    try:
        save_json(SEEN_FILE, cache)
        _dirty = False
    except OSError as error:
        logging.warning("[seen] Impossibile scrivere %s: %s", SEEN_FILE, error)
