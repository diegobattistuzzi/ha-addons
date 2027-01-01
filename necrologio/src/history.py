"""Impara in quali ore le agenzie pubblicano annunci nuovi.

Un annuncio nuovo è comparso tra la scansione precedente e quella attuale: il suo peso viene
distribuito su tutto quell'intervallo.
"""
import logging
import os
import time
from datetime import datetime

from config import DATA_DIR
from storage import load_json, save_json

HISTORY_FILE = os.path.join(DATA_DIR, "history.json")
MAX_AGE_SECONDS = 120 * 24 * 3600
MAX_WINDOW_SECONDS = 24 * 3600  # oltre (add-on spento) l'orario non dice nulla
MAX_KNOWN = 300
MAX_EVENTS = 500
MIN_GLOBAL = 30  # annunci necessari, tra tutte le agenzie, prima di adattare
BLEND = 20  # peso dell'andamento generale finché un'agenzia ha pochi dati propri
WEEKDAY_MIN = 100


def _slices(start, end):
    """(ora, giorno della settimana, secondi) per ogni tratto orario dell'intervallo."""
    while start < end:
        moment = datetime.fromtimestamp(start)
        step = min(end - start, 3600 - moment.minute * 60 - moment.second or 3600)
        yield moment.hour, moment.weekday(), step
        start += step


class History:
    def __init__(self, path=HISTORY_FILE, clock=time.time):
        self.path = path
        self.clock = clock
        self.data = load_json(path, {})
        self._profiles = None

    def observe(self, source_id, urls):
        """Da chiamare con l'elenco pubblicato dall'agenzia, dopo ogni lettura riuscita."""
        if not urls:
            return
        now = int(self.clock())
        record = self.data.setdefault(source_id, {"known": [], "events": [], "checked": None})
        known = set(record["known"])
        new = [u for u in urls if u not in known]
        # La prima lettura serve solo da riferimento.
        if new and record["checked"] and now - record["checked"] <= MAX_WINDOW_SECONDS:
            record["events"].append([record["checked"], now, len(new)])
        record["events"] = [e for e in record["events"] if now - e[1] <= MAX_AGE_SECONDS][-MAX_EVENTS:]
        record["known"] = (new + record["known"])[:MAX_KNOWN]
        record["checked"] = now
        self._profiles = None
        try:
            save_json(self.path, self.data)
        except OSError as error:
            logging.warning("[history] Impossibile scrivere %s: %s", self.path, error)

    def profiles(self):
        """({agenzia: 24 pesi orari}, 7 pesi per giorno della settimana)."""
        if self._profiles is None:
            hours, days = {}, [0.0] * 7
            for source_id, record in self.data.items():
                bins = hours.setdefault(source_id, [0.0] * 24)
                for start, end, count in record.get("events", []):
                    for hour, weekday, seconds in _slices(start, end):
                        share = count * seconds / max(end - start, 1)
                        bins[hour] += share
                        days[weekday] += share
            self._profiles = hours, days
        return self._profiles

    def count(self, source_id):
        return round(sum(self.profiles()[0].get(source_id, [])))

    def hourly_rate(self, source_id):
        """24 valori con media 1 (1 = attività normale), None se i dati sono insufficienti."""
        hours, _ = self.profiles()
        overall = [sum(column) for column in zip(*hours.values())] if hours else []
        total = sum(overall)
        if total < MIN_GLOBAL:
            return None
        own = hours.get(source_id, [0.0] * 24)
        n = sum(own)
        # own/n è il profilo dell'agenzia, overall/total quello generale.
        blended = [(own[h] + BLEND * overall[h] / total) / (n + BLEND) for h in range(24)]
        return [value * 24 for value in blended]

    def day_factor(self, weekday):
        _, days = self.profiles()
        total = sum(days)
        return (days[weekday] + 5) / (total / 7 + 5) if total >= WEEKDAY_MIN else 1.0

    def active_hours(self, source_id):
        """Fasce più attive, es. '08-12, 17-19'."""
        rate = self.hourly_rate(source_id)
        if not rate:
            return ""
        ranges = []
        for hour in (h for h in range(24) if rate[h] > 1.3):
            if ranges and ranges[-1][1] == hour:
                ranges[-1][1] = hour + 1
            else:
                ranges.append([hour, hour + 1])
        return ", ".join(f"{a:02d}-{b:02d}" for a, b in ranges)
