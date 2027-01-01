import json
import logging
import mimetypes
import os
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from jinja2 import Environment, FileSystemLoader

import mqtt_publisher
import seen
from ai_extraction import clear_ai_cache
from calendar_ics import build_calendar
from config import load_config
from images import SHARE_IMAGES_DIR, persist_images, remove_unused_images
from schedule import Schedule
from scraper import is_hidden, new_run_state, scrape_source, sort_items
from sources import SOURCES, SOURCES_BY_ID
from storage import SHARE_FILE, read_data, write_data

config = load_config()
templates = Environment(
    loader=FileSystemLoader(os.path.join(os.path.dirname(os.path.abspath(__file__)), "views")),
    autoescape=True,
)

# Una sola scansione alla volta.
scan_lock = threading.Lock()
state = {"items": [], "last_update": None, "last_error": None}
schedule = Schedule(config)
HOUSEKEEPING_SECONDS = 3600


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def visible(items):
    return [i for i in items if not i.get("hidden_old")]


def publish(new_items=()):
    mqtt_publisher.publish_update(config, state["items"], state["last_update"], list(new_items))


def commit(items):
    """Salva e pubblica solo se qualcosa è cambiato."""
    previous = state["items"]
    if items == previous:
        return
    known = {i.get("id") for i in previous}
    state["items"] = items
    state["last_update"] = now_iso()
    write_data(items)
    publish([i for i in visible(items) if i.get("id") not in known])


def apply_results(results):
    """Sostituisce gli annunci delle sole agenzie lette con successo e aggiorna i "vecchi" delle altre."""
    merged = {}
    for item in state["items"]:
        source = SOURCES_BY_ID.get(item.get("source_id"))
        if item.get("source_id") not in results:
            merged[item["id"]] = {**item, "hidden_old": is_hidden(item, source)} if source else item
    for found in results.values():
        merged.update({i["id"]: i for i in found})
    # Ordine stabile a parità di data, altrimenti cambierebbe a seconda dell'agenzia appena letta.
    commit(sort_items(merged[key] for key in sorted(merged)))


def collect(source, run_state, send=None, progress=None):
    """Legge un'agenzia. None se il sito non risponde."""
    def listed(urls):
        schedule.history.observe(source["id"], urls)

    found = scrape_source(source, config, state["items"], run_state, progress, listed)
    schedule.record(source["id"], found is not None)
    if found is None:
        state["last_error"] = f"{source['label']}: sito non raggiungibile"
    elif config["save_images"]:
        if send:
            send("persist", {"status": f"Download immagini: {source['label']}"})
        persist_images(found)
    return found


def refresh_all(send=None):
    if not scan_lock.acquire(blocking=False):
        return {"ok": False, "skipped": True, "reason": "already_running", "error": "Scansione già in corso"}
    try:
        state["last_error"] = None
        sources = schedule.enabled()
        run_state = new_run_state()
        results = {}
        if send:
            send("start", {"source": "Tutte le sorgenti", "status": "Inizio scansione completa...", "totalSources": len(sources)})
        for index, source in enumerate(sources):
            progress = None
            if send:
                position = {"source": source["label"], "currentSource": index + 1, "totalSources": len(sources)}
                send("source", {"sourceId": source["id"], **position})

                def progress(p, index=index, position=position):
                    share = p["current"] / max(p["total"], 1)
                    send("progress", {**p, **position, "percent": round((index + share) / len(sources) * 100)})

            found = collect(source, run_state, send, progress)
            if found is not None:
                results[source["id"]] = found
        if send:
            send("merge", {"status": "Merge finale e pubblicazione..."})
        apply_results(results)
        logging.info("[refresh] Completato: %d necrologi", len(state["items"]))
        return {"ok": True, "skipped": False, "count": len(state["items"])}
    except Exception as error:
        state["last_error"] = str(error)
        logging.exception("[refresh] Errore")
        return {"ok": False, "error": str(error)}
    finally:
        scan_lock.release()


def scan_one(source, send=None):
    """Da chiamare con scan_lock già acquisito."""
    progress = None
    if send:

        def progress(p):
            percent = round(p["current"] / max(p["total"], 1) * 100)
            send("progress", {**p, "percent": percent, "source": source["label"]})

    found = collect(source, new_run_state(), send, progress)
    if found is None:
        return {"ok": False, "error": "Sito non raggiungibile: conservati i dati precedenti"}
    if send:
        send("merge", {"status": "Merge con dati precedenti..."})
    apply_results({source["id"]: found})
    logging.info("[refresh-source] %s: %d necrologi", source["label"], len(found))
    return {"ok": True, "count": len(found), "source": source["label"], "last_update": state["last_update"]}


def refresh_source(source, send=None):
    if not scan_lock.acquire(blocking=False):
        return {"ok": False, "error": "Scansione già in corso"}
    try:
        state["last_error"] = None
        if send:
            send("start", {"source": source["label"], "status": "Inizio scansione..."})
        return scan_one(source, send)
    except Exception as error:
        state["last_error"] = str(error)
        logging.exception("[refresh-source] Errore %s", source["label"])
        return {"ok": False, "error": str(error)}
    finally:
        scan_lock.release()


def display_datetime(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return "n.d."
    return parsed.astimezone().strftime("%d/%m/%Y, %H:%M:%S")


def latest_download(items):
    return display_datetime(max((i.get("downloaded_at") or i.get("scraped_at") or "" for i in items), default=""))


def schedule_text(source_id):
    def moment(epoch):
        return datetime.fromtimestamp(epoch).strftime("%d/%m %H:%M")

    upcoming = schedule.next_scan(source_id)
    if upcoming is None:
        return "scansione automatica disattivata"
    last = schedule.last_scan(source_id)
    failed = "" if schedule.records.get(source_id, {}).get("ok", True) else " (fallita)"
    text = f"ultima {moment(last) + failed if last else 'mai'} · prossima {moment(upcoming) if upcoming else 'in coda'}"
    hours = schedule.history.active_hours(source_id)
    seen_count = schedule.history.count(source_id)
    return f"{text} · fasce attive: {hours or 'non ancora note'} ({seen_count} nuovi osservati)"


def render_summary(include_hidden, town, show_summary):
    all_items = state["items"]
    items = all_items if include_hidden else visible(all_items)
    if town:
        items = [i for i in items if str(i.get("paese") or "").strip().lower() == town]

    groups = {s["id"]: {"label": s["label"], "url": s["list_url"], "items": []} for s in SOURCES}
    for item in items:
        key = item.get("source_id") or "sconosciuta"
        fallback = {"label": item.get("source") or "Sconosciuta", "url": item.get("source_url") or "", "items": []}
        groups.setdefault(key, fallback)["items"].append(item)

    updated = display_datetime(state["last_update"])
    return templates.get_template("summary.html").render(
        updatedAt="mai" if updated == "n.d." else updated,
        includeHidden=include_hidden,
        hiddenCount=len(all_items) - len(visible(all_items)),
        selectedTown=town.title(),
        showSummary=show_summary,
        sourceSummaryUpdatedAt=updated,
        sourceCount=len(groups),
        sourceGroups=[
            {
                "sourceId": key,
                "label": g["label"],
                "sourceUrl": g["url"],
                "count": len(g["items"]),
                "latestDownloadedAt": latest_download(g["items"]),
                "schedule": schedule_text(key) if key in SOURCES_BY_ID else "",
            }
            for key, g in sorted(groups.items(), key=lambda pair: len(pair[1]["items"]), reverse=True)
        ],
        items=[
            {
                **i,
                "displayDownloadedAt": display_datetime(i.get("downloaded_at") or i.get("scraped_at")),
                "displaySourceLabel": i.get("source") or i.get("source_id") or "Sorgente sconosciuta",
            }
            for i in sort_items(items)
        ],
    )


def to_int(value, fallback):
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


class Handler(BaseHTTPRequestHandler):
    server_version = "Necrologi"

    def log_message(self, fmt, *args):
        logging.debug("[http] " + fmt, *args)

    def reply(self, body, content_type="application/json; charset=utf-8", status=200, headers=None):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def not_found(self):
        self.reply({"ok": False, "error": "Not found"}, status=404)

    def stream(self, work):
        """Server-Sent Events. La scansione prosegue anche se il browser si disconnette."""
        if scan_lock.locked():
            return self.reply({"ok": False, "error": "Already scanning"}, status=409)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        alive = [True]

        def send(event, data):
            if not alive[0]:
                return
            try:
                payload = json.dumps({**data, "at": now_iso()}, ensure_ascii=False)
                self.wfile.write(f"event: {event}\ndata: {payload}\n\n".encode())
                self.wfile.flush()
            except OSError:
                alive[0] = False

        result = work(send)
        send("complete", result)

    def query(self):
        parsed = urlparse(self.path)
        path = "/" + parsed.path.strip("/")
        return path, {k: v[-1] for k, v in parse_qs(parsed.query).items()}

    def do_GET(self):
        path, query = self.query()
        include_hidden = query.get("include_hidden", "").lower() == "true"
        pool = state["items"] if include_hidden else visible(state["items"])
        hidden_count = len(state["items"]) - len(visible(state["items"]))

        if path in ("/", "/web"):
            html = render_summary(include_hidden, query.get("town", "").strip().lower(), query.get("summary", "").lower() != "false")
            return self.reply(html, "text/html; charset=utf-8")
        if path == "/health":
            return self.reply(
                {
                    "status": "ok",
                    "running": scan_lock.locked(),
                    "last_update": state["last_update"],
                    "items": len(visible(state["items"])),
                    "hidden_items": hidden_count,
                    "last_error": state["last_error"],
                }
            )
        if path == "/obituaries":
            town = query.get("town", "").strip().lower()
            if town:
                pool = [i for i in pool if str(i.get("paese") or "").lower() == town]
            limit = to_int(query.get("limit"), 0)
            if limit > 0:
                pool = pool[:limit]
            return self.reply(
                {"updated_at": state["last_update"], "count": len(pool), "hidden_count": hidden_count, "items": pool}
            )
        if path == "/obituaries/latest":
            pool = pool[: max(1, to_int(query.get("limit"), 10))]
            return self.reply({"updated_at": state["last_update"], "count": len(pool), "items": pool})
        if path == "/calendar.ics":
            wanted = [t.strip().lower() for t in query.get("towns", "").split(",") if t.strip()]
            towns = list(dict.fromkeys(wanted or [t.strip().lower() for t in config["towns"]]))
            pool = sort_items([i for i in pool if str(i.get("paese") or "").strip().lower() in towns])
            return self.reply(
                build_calendar(pool, f"Funerali - {', '.join(towns)}"),
                "text/calendar; charset=utf-8",
                headers={"Content-Disposition": 'inline; filename="funerali.ics"'},
            )
        if path.startswith("/images/"):
            name = os.path.basename(unquote(path))
            file_path = os.path.join(SHARE_IMAGES_DIR, name)
            if not os.path.isfile(file_path):
                return self.not_found()
            with open(file_path, "rb") as handle:
                # Il nome deriva dall'URL di origine: il browser può tenerla in cache.
                return self.reply(
                    handle.read(),
                    mimetypes.guess_type(name)[0] or "application/octet-stream",
                    headers={"Cache-Control": "public, max-age=604800"},
                )
        if path == "/refresh-stream":
            return self.stream(refresh_all)
        if path.startswith("/refresh-source-stream/"):
            source = SOURCES_BY_ID.get(unquote(path.rsplit("/", 1)[1]))
            if not source:
                return self.reply({"ok": False, "error": "Invalid source ID"}, status=400)
            return self.stream(lambda send: refresh_source(source, send))
        return self.not_found()

    def do_POST(self):
        path, query = self.query()
        if path == "/refresh":
            return self.reply({**refresh_all(), "last_update": state["last_update"]})
        if path == "/clear-ai-cache":
            clear_ai_cache()
            seen.clear()
            result = {"ok": True, "cache_cleared": True}
            if query.get("refresh", "").lower() == "true":
                result.update(refresh=refresh_all(), last_update=state["last_update"])
            return self.reply(result)
        if path == "/mqtt-republish":
            simulate = query.get("simulate_new", "").lower() == "true"
            new_items = visible(state["items"]) if simulate else []
            publish(new_items)
            return self.reply({"ok": True, "simulate_new": simulate, "count": len(visible(state["items"]))})

        action, _, source_id = path.lstrip("/").partition("/")
        if action in ("reset-source", "refresh-source"):
            source = SOURCES_BY_ID.get(unquote(source_id))
            if not source:
                return self.reply({"ok": False, "error": "Invalid source ID"}, status=400)
            if action == "refresh-source":
                return self.reply({**refresh_source(source), "last_update": state["last_update"]})
            if not scan_lock.acquire(blocking=False):
                return self.reply({"ok": False, "error": "Scansione in corso, riprova al termine"})
            try:
                kept = [i for i in state["items"] if i.get("source_id") != source["id"]]
                removed = len(state["items"]) - len(kept)
                seen.forget_source(source["id"])
                commit(kept)
            finally:
                scan_lock.release()
            return self.reply({"ok": True, "removed": removed, "last_update": state["last_update"]})
        return self.not_found()


def housekeeping():
    apply_results({})  # nasconde i funerali passati anche se nessuna agenzia è in scadenza
    remove_unused_images(state["items"])


def scheduler():
    mqtt_publisher.init_mqtt(config, on_ready=publish)
    next_housekeeping = 0
    while True:
        try:
            source = schedule.due()
            if source:
                with scan_lock:
                    state["last_error"] = None
                    scan_one(source)
            if time.time() >= next_housekeeping:
                with scan_lock:
                    housekeeping()
                next_housekeeping = time.time() + HOUSEKEEPING_SECONDS
            if source:
                continue
        except Exception as error:
            state["last_error"] = str(error)
            logging.exception("[scheduler] Errore")
        time.sleep(30)


def main():
    level = {"trace": "DEBUG", "warn": "WARNING"}.get(config["log_level"], config["log_level"].upper())
    logging.basicConfig(level=level, format="[%(asctime)s] %(levelname)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    for noisy in ("urllib3",):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    state["items"] = read_data()
    last_runs = [r["last_run"] for r in schedule.records.values()]
    if state["items"] and last_runs:
        state["last_update"] = datetime.fromtimestamp(max(last_runs), timezone.utc).isoformat().replace("+00:00", "Z")
    if state["items"] and not os.path.exists(SHARE_FILE):
        write_data(state["items"])
    server = ThreadingHTTPServer(("0.0.0.0", config["listen_port"]), Handler)
    threading.Thread(target=scheduler, daemon=True).start()
    logging.info("[server] Necrologi add-on in ascolto su porta %d", config["listen_port"])
    server.serve_forever()


if __name__ == "__main__":
    main()
