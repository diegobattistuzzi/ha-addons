"""Scadenze indipendenti per ogni agenzia, conservate tra un riavvio e l'altro."""
import logging
import os
import time

from config import DATA_DIR
from history import History
from sources import SOURCES, SOURCES_BY_ID
from storage import load_json, save_json

SCHEDULE_FILE = os.path.join(DATA_DIR, "schedule.json")
MIN_INTERVAL_MINUTES = 10
# Dopo un errore si riprova prima dell'intervallo normale.
RETRY_SECONDS = 30 * 60
# Con la pianificazione adattiva nessuna agenzia aspetta più di così.
MAX_ADAPTIVE_SECONDS = 12 * 3600
MIN_RATE = 0.05
STEP_SECONDS = 600


class Schedule:
    def __init__(self, config, path=SCHEDULE_FILE, clock=time.time, history=None):
        self.path = path
        self.clock = clock
        self.records = load_json(path, {})
        self.history = history or History(clock=clock)
        self.adaptive = bool(config.get("adaptive_schedule"))
        self.manual = set()  # intervallo impostato a mano: non si adatta
        default = max(MIN_INTERVAL_MINUTES, int(config.get("scan_interval_minutes") or 60))
        self.intervals = {s["id"]: default * 60 for s in SOURCES}

        for override in config.get("sources") or []:
            source_id = str(override.get("id") or "").strip()
            if source_id not in SOURCES_BY_ID:
                logging.warning("[schedule] Agenzia sconosciuta in 'sources': %r", source_id)
            elif override.get("enabled") is False:
                self.intervals.pop(source_id, None)
            elif override.get("interval_minutes"):
                self.intervals[source_id] = max(MIN_INTERVAL_MINUTES, int(override["interval_minutes"])) * 60
                self.manual.add(source_id)

    def enabled(self):
        return [s for s in SOURCES if s["id"] in self.intervals]

    def last_scan(self, source_id):
        return self.records.get(source_id, {}).get("last_run")

    def next_scan(self, source_id):
        """Istante previsto, None se l'agenzia è disattivata, 0 se mai eseguita."""
        interval = self.intervals.get(source_id)
        if interval is None:
            return None
        record = self.records.get(source_id)
        if not record:
            return 0
        # Se la configurazione è cambiata, un intervallo più corto vale subito.
        if record.get("plan") != self._plan(source_id):
            return min(record["next_run"], record["last_run"] + interval)
        return record["next_run"]

    def _plan(self, source_id):
        return [self.intervals.get(source_id), self.adaptive and source_id not in self.manual]

    def _adaptive_delay(self, source_id, interval, now):
        """Stesso numero medio di scansioni dell'intervallo base, concentrate nelle ore attive."""
        rate = self.history.hourly_rate(source_id)
        if not rate:
            return interval
        spent, delay = 0.0, 0
        while spent < 1 and delay < MAX_ADAPTIVE_SECONDS:
            moment = time.localtime(now + delay)
            weight = rate[moment.tm_hour] * self.history.day_factor(moment.tm_wday)
            spent += max(MIN_RATE, weight) * STEP_SECONDS / interval
            delay += STEP_SECONDS
        return delay

    def due(self):
        """L'agenzia scaduta da più tempo, oppure None."""
        now = self.clock()
        late = [s for s in self.enabled() if self.next_scan(s["id"]) <= now]
        return min(late, key=lambda s: self.next_scan(s["id"]), default=None)

    def record(self, source_id, ok):
        now = self.clock()
        interval = self.intervals.get(source_id)
        delay = 0
        if interval:
            delay = interval if ok else min(interval, RETRY_SECONDS)
            if ok and self._plan(source_id)[1]:
                delay = self._adaptive_delay(source_id, interval, now)
            if ok and source_id not in self.records:
                # Alla prima esecuzione sfalsa le scadenze, così non ricadono tutte insieme.
                ids = [s["id"] for s in self.enabled()]
                delay = interval * (len(ids) - ids.index(source_id)) / len(ids)
        self.records[source_id] = {"last_run": int(now), "next_run": int(now + delay), "ok": ok, "plan": self._plan(source_id)}
        try:
            save_json(self.path, self.records)
        except OSError as error:
            logging.warning("[schedule] Impossibile scrivere %s: %s", self.path, error)
