"""OCR con il Tesseract nativo: un processo alla volta, un solo thread, a bassa priorità."""
import logging
import os
import re
import shutil
import subprocess

import http_client
from utils import extract_funeral_date, find_town, normalize_text

TIMEOUT_SECONDS = 120


def is_likely_image_url(url):
    value = (url or "").lower()
    return bool(value) and not value.startswith("data:") and bool(re.search(r"\.(jpg|jpeg|png|webp)(\?|$)", value))


def parse_tsv(tsv):
    words, scores = [], []
    for line in tsv.splitlines()[1:]:
        columns = line.split("\t")
        if len(columns) == 12 and columns[11].strip():
            words.append(columns[11])
            scores.append(float(columns[10]))
    return normalize_text(" ".join(words)), (sum(scores) / len(scores) if scores else None)


def run_ocr_from_image(image_url, towns):
    """Ritorna None se l'URL non è un'immagine; solleva eccezione in caso di errore."""
    if not is_likely_image_url(image_url):
        logging.debug("[ocr] Skippato (URL non immagine): %s", image_url)
        return None

    image = http_client.get(image_url, "image/*,*/*;q=0.8", timeout=30).content
    logging.info("[ocr] Immagine scaricata (%d KB): %s", len(image) // 1024, image_url)

    command = ["tesseract", "stdin", "stdout", "-l", "ita", "tsv"]
    if shutil.which("nice"):
        command = ["nice", "-n", "10", *command]
    result = subprocess.run(
        command,
        input=image,
        capture_output=True,
        timeout=TIMEOUT_SECONDS,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        check=True,
    )

    text, confidence = parse_tsv(result.stdout.decode("utf-8", "replace"))
    town = find_town(text, towns)
    funeral_date = extract_funeral_date(text)
    logging.info(
        "[ocr] Risultato | confidence=%s | town=%s | funeralDate=%s",
        f"{confidence:.1f}" if confidence is not None else "n/a",
        town or "non trovata",
        funeral_date or "non trovata",
    )
    return {"text": text, "town": town, "funeral_date": funeral_date, "confidence": confidence}
