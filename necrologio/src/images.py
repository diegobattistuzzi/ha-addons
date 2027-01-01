import hashlib
import logging
import os
import re
import time

import http_client
from config import SHARE_DIR

SHARE_IMAGES_DIR = os.path.join(SHARE_DIR, "necrologi_images")


def filename_for_url(url):
    clean = url.split("?")[0].lower()
    extension = next((e for e in (".png", ".webp", ".gif") if clean.endswith(e)), ".jpg")
    return hashlib.sha1(url.encode()).hexdigest() + extension


def download_image(url, destination):
    temp = f"{destination}.tmp"
    with http_client.get(url, "image/*,*/*;q=0.8", stream=True) as response:
        with open(temp, "wb") as handle:
            for chunk in response.iter_content(64 * 1024):
                handle.write(chunk)
    os.replace(temp, destination)


def remove_unused_images(items, min_age_seconds=24 * 3600):
    """Cancella le immagini scaricate dall'add-on che nessun annuncio usa più."""
    used = {os.path.basename(i["foto_file"]) for i in items if i.get("foto_file")}
    removed = 0
    try:
        with os.scandir(SHARE_IMAGES_DIR) as entries:
            for entry in entries:
                ours = re.fullmatch(r"[0-9a-f]{40}\.(jpg|png|webp|gif)(\.tmp)?", entry.name)
                if ours and entry.name not in used and time.time() - entry.stat().st_mtime > min_age_seconds:
                    os.remove(entry.path)
                    removed += 1
    except OSError as error:
        logging.warning("[images] Pulizia non riuscita: %s", error)
    if removed:
        logging.info("[images] Rimosse %d immagini non più usate", removed)


def persist_images(items):
    os.makedirs(SHARE_IMAGES_DIR, exist_ok=True)
    for item in items:
        item["foto_file"] = item["foto_api_url"] = None
        url = item.get("foto")
        if not url:
            continue
        try:
            name = filename_for_url(url)
            path = os.path.join(SHARE_IMAGES_DIR, name)
            if not os.path.exists(path):
                download_image(url, path)
            item["foto_file"] = f"/share/necrologi_images/{name}"
            item["foto_api_url"] = f"/images/{name}"
        except Exception as error:
            logging.warning("[images] Errore download %s: %s", url, error)
    return items
