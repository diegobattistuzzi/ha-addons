# Changelog

## 0.2.0

### Novità
- Ogni agenzia ha la propria scadenza di scansione. La nuova opzione `sources` permette di cambiare l'intervallo di una singola agenzia o di disattivarla.
- La pagina web mostra, per ogni agenzia, l'ultima scansione e la prossima.
- L'add-on registra in quali ore compaiono annunci nuovi (`/data/history.json`) e mostra le fasce attive di ogni agenzia.
- Con `adaptive_schedule: true` le scansioni si concentrano nelle ore attive, con almeno un controllo ogni 12 ore. Spenta di default.

### Prestazioni
- Add-on riscritto in Python.
- OCR con il Tesseract nativo (solo italiano), un'immagine alla volta e a bassa priorità.
- Gli annunci scartati vengono ricordati per 7 giorni e non rielaborati a ogni scansione.
- Pausa minima tra le richieste ai siti e una sola scansione alla volta.
- Le foto restano nella cache del browser per 7 giorni.
- Le foto non più usate in `/share/necrologi_images` vengono cancellate.
- Dati e MQTT vengono scritti solo quando cambia qualcosa.

### Correzioni
- San Pietro Faldon: l'OCR leggeva il logo del sito invece dell'epigrafe.
- Se un sito non risponde, i suoi annunci restano invece di sparire.
- L'età mancante non viene più mostrata come "0".
- Gli a capo nella descrizione degli eventi del calendario sono corretti.

### Da sapere prima di aggiornare
- `ocr_max_items_per_run` non è più un limite per agenzia: vale per ogni scansione (completa o di una singola agenzia) nel suo insieme.
- `updated_at` indica l'ultima modifica dei dati, non l'ultima scansione.
