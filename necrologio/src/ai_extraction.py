import hashlib
import json
import logging
import os
import re
import time

import requests

from config import DATA_DIR
from storage import load_json, save_json
from utils import (
    DATE_PATTERN,
    NOISY_CONTEXT,
    date_to_sortable_number,
    extract_funeral_date,
    higher_date,
    normalize_text,
)

AI_CACHE_FILE = os.path.join(DATA_DIR, "ai_cache.json")
AI_CACHE_MAX_ENTRIES = 2000
FIELDS = ("parenti", "luogo_funerale", "data_funerale", "ora_funerale", "rosario", "anni")

_cache = None


def _load_cache():
    global _cache
    if _cache is None:
        _cache = load_json(AI_CACHE_FILE, {})
    return _cache


def _save_cache():
    global _cache
    cache = _load_cache()
    if len(cache) > AI_CACHE_MAX_ENTRIES:
        recent = sorted(cache.items(), key=lambda pair: pair[1].get("saved_at", 0), reverse=True)
        _cache = dict(recent[:AI_CACHE_MAX_ENTRIES])
    try:
        save_json(AI_CACHE_FILE, _cache)
    except OSError as error:
        logging.warning("[ai] Cache non scrivibile: %s", error)


def clear_ai_cache():
    _load_cache().clear()
    _save_cache()


def clean_text(text):
    text = text or ""
    text = re.sub(r"<(script|style)\b[^>]*>[\s\S]*?</\1>", "", text, flags=re.I)
    text = re.sub(r"\{[\s\S]*?\}", "", text)
    text = re.sub(r"<!--[\s\S]*?-->", "", text)
    text = re.sub(r"(Utilizziamo i cookie|cookie classified as|Necessary cookies|cookielawinfo)[\s\S]*", "", text, flags=re.I)
    return re.sub(r"\s\s+", " ", text).strip()


def _cache_key(text):
    return hashlib.sha1(clean_text(text)[:6000].encode()).hexdigest()


def _search(pattern, text, group=1):
    match = re.search(pattern, normalize_text(text), re.I)
    return (normalize_text(match[group]) or None) if match else None


def extract_parents(text):
    found = _search(
        r"(ne danno il triste annuncio|a darne il triste annuncio|annunciano con dolore|lasciano nel dolore)([^.]{0,280})",
        text,
        2,
    )
    if not found:
        return None
    found = re.sub(r"^(la|i|gli)\s+", "", found, flags=re.I)
    return re.sub(r"(i funerali|le esequie|il rosario).*$", "", found, flags=re.I).strip() or None


def extract_funeral_place(text):
    return _search(
        r"(i funerali|le esequie|la cerimonia funebre)[^.]{0,220}?(?:presso|nella|nel|alla|al)\s+([^.;,\n]{4,180})",
        text,
        2,
    )


def normalize_time(value):
    match = re.search(r"\b(\d{1,2})[:.](\d{2})\b", normalize_text(value))
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        return None
    return f"{int(match[1]):02d}:{match[2]}"


def extract_funeral_time(text):
    found = _search(
        r"(funeral[ei]|esequie|cerimonia(?:\s+funebre)?|rito funebre)[^.\n]{0,220}?(?:alle?\s+ore\s*|ore\s*)(\d{1,2}[:.]\d{2})",
        text,
        2,
    ) or _search(r"\b(?:alle?\s+ore\s*|ore\s*)(\d{1,2}[:.]\d{2})\b", text)
    return normalize_time(found)


def extract_highest_funeral_date(text):
    value = normalize_text(text)
    context_words = r"(funeral[ei]|esequie|cerimonia(?:\s+funebre)?|rosario|rito funebre)"
    candidates = []
    for match in re.finditer(DATE_PATTERN, value, re.I):
        context = value[max(0, match.start() - 140) : match.end() + 140]
        if re.search(context_words, context, re.I) and not NOISY_CONTEXT.search(context):
            candidates.append(match[0])
    return max(filter(date_to_sortable_number, candidates), key=date_to_sortable_number, default=None)


def extract_age(text):
    for pattern in (r"\bdi\s+anni\s+(\d{1,3})\b", r"\bdi\s+(\d{1,3})\s+anni\b", r"\banni\s+(\d{1,3})\b", r"\beta\s+(\d{1,3})\b"):
        found = _search(pattern, text)
        if found and 1 <= int(found) <= 120:
            return int(found)
    return None


def _to_str(value):
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value)
    return normalize_text(value)


def _to_age(value):
    try:
        return int(float(value)) or None
    except (TypeError, ValueError):
        return None


def _ask_home_assistant(text, options):
    supervisor_token = normalize_text(os.environ.get("SUPERVISOR_TOKEN"))
    configured = normalize_text(options.get("ha_access_token"))
    token = configured or supervisor_token
    if not token:
        logging.warning("[ai] Nessun token disponibile (ha_access_token/SUPERVISOR_TOKEN): salto AI.")
        return None

    payload = {
        "text": "Estrai da questo annuncio funebre SOLO JSON valido senza spiegazioni con chiavi: "
        "parenti (stringa unica con tutti i nomi e grado parentela separati da virgola, NON array), luogo_funerale, "
        "data_funerale, ora_funerale, rosario, anni (eta del defunto come numero intero, vuoto se non disponibile). "
        "data_funerale in formato gg/mm/aaaa. Se trovi piu date funerale, scegli quella PIU ALTA. "
        "ora_funerale in formato HH:mm. Tutti i valori devono essere stringhe tranne anni. "
        f'Usa stringa vuota se non disponibile. Testo: "{clean_text(text)[:6000]}"',
        "language": "it",
    }
    if options.get("ai_agent_id"):
        payload["agent_id"] = options["ai_agent_id"]

    headers = {"Authorization": f"Bearer {token}"}
    if not configured:
        headers["X-Supervisor-Token"] = supervisor_token

    url = (options.get("ha_api_url") or "http://supervisor/core/api").rstrip("/") + "/conversation/process"
    timeout = max(3000, options.get("ai_timeout_ms") or 15000) / 1000
    for attempt in (1, 2):
        try:
            response = requests.post(url, json=payload, headers=headers, timeout=timeout)
            break
        except requests.Timeout:
            if attempt == 2:
                raise
            logging.warning("[ai] Timeout (tentativo 1/2), riprovo...")
    response.raise_for_status()

    speech = ((response.json().get("response") or {}).get("speech") or {}).get("plain", {}).get("speech", "")
    logging.debug("[ai] Speech AI: %s", speech)
    match = re.search(r"\{[\s\S]*\}", normalize_text(speech))
    try:
        parsed = json.loads(match[0]) if match else None
    except ValueError:
        parsed = None
    if not isinstance(parsed, dict):
        return None

    return {
        "parenti": _to_str(parsed.get("parenti")) or None,
        "luogo_funerale": _to_str(parsed.get("luogo_funerale")) or None,
        "data_funerale": higher_date(_to_str(parsed.get("data_funerale")), extract_highest_funeral_date(text)),
        "ora_funerale": normalize_time(_to_str(parsed.get("ora_funerale"))) or extract_funeral_time(text),
        "rosario": _to_str(parsed.get("rosario")) or None,
        "anni": _to_age(parsed.get("anni")),
    }


def _merge(heuristics, ai, used):
    merged = {field: heuristics[field] or ai.get(field) for field in FIELDS}
    merged["data_funerale"] = higher_date(heuristics["data_funerale"], ai.get("data_funerale"))
    merged["ai_used"] = used
    return merged


def extract_announcement_details(body_text, options, ai_state):
    heuristics = {
        "parenti": extract_parents(body_text),
        "luogo_funerale": extract_funeral_place(body_text),
        "data_funerale": higher_date(extract_funeral_date(body_text), extract_highest_funeral_date(body_text)),
        "ora_funerale": extract_funeral_time(body_text),
        "rosario": extract_rosary(body_text),
        "anni": extract_age(body_text),
    }
    plain = {**heuristics, "ai_used": False}

    if not options.get("enable_ai_extraction"):
        return plain
    if options.get("ai_only_when_missing") and all(heuristics.values()):
        return plain

    key = _cache_key(body_text)
    cached = _load_cache().get(key)
    if isinstance(cached, dict):
        return _merge(heuristics, cached, False)
    if ai_state["auth_failed"] or ai_state["used"] >= options["ai_max_items_per_run"]:
        return plain

    try:
        ai = _ask_home_assistant(body_text, options)
    except Exception as error:
        status = getattr(getattr(error, "response", None), "status_code", None)
        if status == 401:
            ai_state["auth_failed"] = True
        logging.warning("[ai] Errore estrazione AI: %s", error)
        return plain

    ai_state["used"] += 1
    if not ai:
        return {**heuristics, "ai_used": True}
    _load_cache()[key] = {**ai, "saved_at": int(time.time() * 1000)}
    _save_cache()
    return _merge(heuristics, ai, True)


def extract_rosary(text):
    return _search(r"(il\s+rosario[^.\n]{0,220})", text)
