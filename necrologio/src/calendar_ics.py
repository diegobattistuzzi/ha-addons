import re
from datetime import datetime, timedelta

from utils import normalize_text


def _escape(value):
    text = str(value or "").replace("\\", "\\\\")
    text = re.sub(r"\r?\n", r"\\n", text)
    return text.replace(",", "\\,").replace(";", "\\;")


def _parse(date_value, time_value):
    match = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", normalize_text(date_value))
    if not match:
        return None
    try:
        start = datetime(int(match[3]), int(match[2]), int(match[1]))
    except ValueError:
        return None
    clock = re.match(r"^(\d{1,2}):(\d{2})$", normalize_text(time_value))
    if clock and int(clock[1]) <= 23 and int(clock[2]) <= 59:
        return start.replace(hour=int(clock[1]), minute=int(clock[2])), True
    return start, False


def build_calendar(items, name):
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//necrologio//funerali//IT",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(name)}",
    ]
    for item in items:
        parsed = _parse(item.get("data_funerale"), item.get("ora_funerale"))
        if not parsed:
            continue
        start, timed = parsed
        full_name = item.get("full_name") or "Funerale"
        town = item.get("paese")
        place = item.get("luogo_funerale")
        description = [
            f"{label}: {value}"
            for label, value in (
                ("Paese", town),
                ("Luogo", place),
                ("Parenti", item.get("parenti")),
                ("Annuncio", item.get("obituary_url")),
            )
            if value
        ]
        lines += [
            "BEGIN:VEVENT",
            f"UID:{_escape(item.get('id') or full_name)}@necrologio",
            f"DTSTAMP:{stamp}",
        ]
        if timed:
            lines += [
                f"DTSTART:{start:%Y%m%dT%H%M%S}",
                f"DTEND:{start + timedelta(hours=1):%Y%m%dT%H%M%S}",
            ]
        else:
            lines += [
                f"DTSTART;VALUE=DATE:{start:%Y%m%d}",
                f"DTEND;VALUE=DATE:{start + timedelta(days=1):%Y%m%d}",
            ]
        if place:
            lines.append(f"LOCATION:{_escape(place)}")
        lines.append(f"SUMMARY:{_escape(f'Funerale {full_name}' + (f' - {town}' if town else ''))}")
        if description:
            lines.append("DESCRIPTION:" + _escape("\n".join(description)))
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
