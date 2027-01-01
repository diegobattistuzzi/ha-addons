import threading
import time

import requests

USER_AGENT = "Mozilla/5.0 (compatible; HomeAssistantNecrologiBot/1.0)"
MIN_INTERVAL_SECONDS = 0.5

_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT
_lock = threading.Lock()
_last_request = 0.0


def get(url, accept, timeout=25, stream=False):
    """GET con una pausa minima tra le richieste, per distribuire il carico."""
    global _last_request
    with _lock:
        wait = _last_request + MIN_INTERVAL_SECONDS - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()
    response = _session.get(url, headers={"Accept": accept}, timeout=timeout, stream=stream)
    response.raise_for_status()
    return response


def fetch_html(url):
    return get(url, "text/html,application/xhtml+xml").content.decode("utf-8", "replace")
