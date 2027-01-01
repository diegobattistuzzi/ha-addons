import re
import unicodedata
from datetime import date, timedelta
from urllib.parse import urljoin

LETTERS = "A-Za-zÀ-ÖØ-öø-ÿ"
DATE_PATTERN = rf"\d{{1,2}}[/.\-]\d{{1,2}}[/.\-]\d{{2,4}}|\d{{1,2}}\s+[{LETTERS}]+\s+\d{{4}}"
FUNERAL_WORDS = r"funeral[ei]|esequie|cerimonia(?:\s+funebre)?|rosario|rito funebre"
NOISY_CONTEXT = re.compile(r"(pubblicat[oa]|aggiornat[oa]|copyright|cookie|privacy)", re.I)

MONTHS = {
    name: number
    for number, name in enumerate(
        "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split(), 1
    )
}

TOWN_ALIASES = {"godega": ["godega", "bibano"]}


def normalize_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def normalize_for_match(value):
    text = unicodedata.normalize("NFD", normalize_text(value).lower())
    return re.sub(r"[\u0300-\u036f]", "", text)


def absolute_url(base, maybe_relative):
    if not maybe_relative:
        return None
    try:
        result = urljoin(base, str(maybe_relative).strip()).replace(" ", "%20")
    except ValueError:
        return None
    # Scarta URL che contengono letteralmente 'undefined' o 'null'
    return None if re.search(r"/(undefined|null)$", result) else result


def split_name(full_name):
    parts = normalize_text(full_name).split(" ", 1)
    return parts[0], parts[1] if len(parts) > 1 else ""


def clean_person_title(value):
    text = normalize_text(value)
    text = re.sub(rf"\b\d{{1,2}}\s+[{LETTERS}]+\s+\d{{4}}\b", "", text, flags=re.I)
    text = re.sub(r"\b\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}\b", "", text)
    text = re.sub(r"\bore\s+\d{1,2}([:.]\d{2})?\b", "", text, flags=re.I)
    text = re.sub(r"[|\-–—]+\s*$", "", text)
    text = re.sub(r"^necrologio\s+di\s+", "", text, flags=re.I)
    return normalize_text(text)


def find_town(haystack, configured_towns):
    text = normalize_for_match(haystack)
    for town in configured_towns:
        key = normalize_for_match(town)
        if any(alias in text for alias in TOWN_ALIASES.get(key, [key])):
            return town
    return None


def _date_parts(value):
    """(anno, mese, giorno) oppure None."""
    text = normalize_text(value)
    match = re.match(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})$", text)
    if match:
        day, month, year = (int(part) for part in match.groups())
        return (year + 2000 if year < 100 else year), month, day
    match = re.match(r"^(\d{1,2})\s+([a-z]+)\s+(\d{4})$", normalize_for_match(text))
    if match:
        return int(match[3]), MONTHS.get(match[2], 0), int(match[1])
    return None


def is_plausible_date(candidate):
    parts = _date_parts(candidate)
    if not parts:
        return False
    year, month, day = parts
    # Nella forma estesa un mese non riconosciuto (0) è tollerato.
    numeric = not re.search(rf"[{LETTERS}]", candidate)
    return 1 <= day <= 31 and 2020 <= year <= 2100 and (not numeric or 1 <= month <= 12)


def date_to_sortable_number(value):
    parts = _date_parts(value)
    return parts[0] * 10000 + parts[1] * 100 + parts[2] if parts else 0


def parse_date_value(value):
    parts = _date_parts(value)
    if not parts:
        return None
    try:
        return date(*parts)
    except ValueError:
        return None


def is_older_than_days(value, days):
    parsed = parse_date_value(value)
    return bool(parsed and parsed < date.today() - timedelta(days=days))


def higher_date(*values):
    candidates = [normalize_text(v) for v in values]
    candidates = [c for c in candidates if date_to_sortable_number(c)]
    return max(candidates, key=date_to_sortable_number) if candidates else None


def extract_date_from_text(text):
    value = normalize_text(text)
    for pattern in (r"\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}", rf"\d{{1,2}}\s+[{LETTERS}]+\s+\d{{4}}"):
        match = re.search(pattern, value)
        if match and is_plausible_date(match[0]):
            return match[0]
    return None


def extract_funeral_date(text):
    value = normalize_text(text)
    if not value:
        return None

    for pattern, group in (
        (rf"({FUNERAL_WORDS})[^.\n]{{0,180}}({DATE_PATTERN})", 2),
        (rf"({DATE_PATTERN})[^.\n]{{0,120}}({FUNERAL_WORDS})", 1),
    ):
        match = re.search(pattern, value, re.I)
        if match:
            candidate = normalize_text(match[group])
            return candidate if is_plausible_date(candidate) else None

    # Ultimo fallback: date vicine a riferimenti espliciti al funerale.
    for match in re.finditer(DATE_PATTERN, value, re.I):
        context = value[max(0, match.start() - 140) : match.end() + 140]
        if is_plausible_date(match[0]) and re.search(FUNERAL_WORDS, context, re.I) and not NOISY_CONTEXT.search(context):
            return normalize_text(match[0])
    return None
