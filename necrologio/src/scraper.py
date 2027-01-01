import logging
import re
from datetime import date, datetime, timezone
from urllib.parse import unquote, urlparse

import soupsieve
from bs4 import BeautifulSoup

import seen
from ai_extraction import extract_announcement_details
from http_client import fetch_html
from ocr import run_ocr_from_image
from utils import (
    absolute_url,
    clean_person_title,
    date_to_sortable_number,
    extract_date_from_text,
    extract_funeral_date,
    find_town,
    higher_date,
    is_older_than_days,
    normalize_for_match,
    normalize_text,
    split_name,
)

HIDE_AFTER_DAYS = 10

NOISE_TITLE = re.compile(
    r"(onoranze funebri|annunci funebri|necrologi|cordoglio online|condoglianze online|contattaci|servizi|privacy|"
    r"cookie|casa funeraria|powered by|leggi di piu|carica di piu|storie di vita|storia di vita|store di vita)",
    re.I,
)
BODY_CUTOFF = re.compile(
    r"(?:mostra\s+altri\s+necrologi|altri\s+necrologi|post\s+(?:pi[uù]\s+recente|meno\s+recente)|"
    r"articolo\s+(?:successivo|precedente)|invia\s+messaggio|lascia\s+un\s+(?:messaggio|commento)|"
    r"condividi\s+(?:su|il\s+tuo)|iscriviti\s+alla\s+newsletter|privacy\s+policy|utilizziamo\s+i\s+cookie|"
    r"tutti\s+i\s+diritti\s+riservati|designed\s+by)",
    re.I,
)


def parse_html(html):
    return BeautifulSoup(html, "html.parser")


def text_of(element):
    return normalize_text(element.get_text()) if element is not None else ""


def attr_of(root, selector, name):
    element = root.select_one(selector)
    return element.get(name) if element is not None else None


def is_noise_title(title):
    text = normalize_text(title)
    return not text or bool(NOISE_TITLE.search(text))


# --- Elenco -------------------------------------------------------------------


def _parse_standard_links(soup, rule, push):
    card_selector = rule.get("card_selector", "article, li, div")
    for link in soup.select(rule["detail_selector"]):
        href = link.get("href")
        title = text_of(link)
        if not href or not title:
            continue
        if rule.get("skip_if_href_ends_with") and href.endswith(rule["skip_if_href_ends_with"]):
            continue
        if rule.get("skip_if_text_matches") and rule["skip_if_text_matches"].search(title):
            continue
        if rule.get("text_prefix_required") and not rule["text_prefix_required"].search(title):
            continue

        for key in ("strip_text_prefix", "strip_text_regex"):
            if rule.get(key):
                title = normalize_text(rule[key].sub("", title))
        if rule.get("strip_leading_date"):
            title = normalize_text(re.sub(r"^\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}\s*", "", title))

        if not title or is_noise_title(title):
            continue
        if len(title.split(" ")) < rule.get("min_title_words", 2) or len(title) < rule.get("min_title_length", 0):
            continue
        if rule.get("skip_list_page_regex") and rule["skip_list_page_regex"].search(href):
            continue
        if rule.get("required_host_includes") and rule["required_host_includes"] not in href:
            continue
        if rule.get("blocked_url_regex") and rule["blocked_url_regex"].search(href):
            continue

        card = soupsieve.closest(card_selector, link)
        date_hint = None
        if not rule.get("skip_date_hint") and card is not None:
            date_hint = extract_date_from_text(text_of(card))

        image = None
        if card is not None and rule.get("list_image_style_selector"):
            style = attr_of(card, rule["list_image_style_selector"], "style") or ""
            background = re.search(r"background-image\s*:\s*url\((['\"]?)(.*?)\1\)", style, re.I)
            image = normalize_text(background[2]) if background else None
            if not image and rule.get("list_image_src_from_style_selector"):
                image = attr_of(card, rule["list_image_src_from_style_selector"], "src")
        elif card is not None and rule.get("list_image_src_selector"):
            source = attr_of(card, rule["list_image_src_selector"], "src")
            image = source if source and "background" not in source else None

        push(href, title, date_hint, image)


def _parse_title_links(soup, rule, push):
    for heading in soup.select(rule["title_selector"]):
        title = text_of(heading)
        if not title or len(title.split(" ")) < 2 or is_noise_title(title):
            continue

        container = heading.parent
        href = None
        for depth in range(1, rule.get("link_search_depth", 1) + 1):
            if depth > 1:
                container = container.parent
            if container is None:
                break
            link = next((a for a in container.find_all("a") if rule["link_text_match"].search(text_of(a))), None)
            candidate = link.get("href") if link is not None else None
            must_match = rule.get("link_href_must_match")
            if candidate and (not must_match or must_match.search(candidate)):
                href = candidate
                break

        if not href:
            continue
        if rule.get("skip_list_page_regex") and rule["skip_list_page_regex"].search(href):
            continue
        if rule.get("blocked_url_regex") and rule["blocked_url_regex"].search(href):
            continue

        image = attr_of(container, rule["list_image_src_selector"], "src") if rule.get("list_image_src_selector") else None
        push(href, title, extract_date_from_text(text_of(container)), image)


def _time_from_ceremony_text(text):
    match = re.search(r"\balle\s+ore\s*(\d{1,2})[:.](\d{2})\b", text, re.I)
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        return None
    return f"{int(match[1]):02d}:{match[2]}"


def _parse_necrologieonline(soup, push):
    for index, row in enumerate(soup.select(".property-row"), 1):
        content = row.select_one(".property-row-content")
        if content is None:
            continue
        title = text_of(content.select_one(".property-row-title"))
        if not title or len(title.split(" ")) < 2 or is_noise_title(title):
            continue

        body = text_of(content)
        town_hint = None
        for box in content.select(".space_bottom"):
            if re.search(r"comune\s+di\s*:", text_of(box), re.I):
                town_hint = text_of(box.find("strong"))
                break

        funeral_date = extract_funeral_date(body)
        link = row.select_one("a[href*='idd=']")
        idd = re.search(r"[?&]idd=(\d+)", link.get("href", "")) if link is not None else None
        age = re.search(r"\banni\s+(\d{1,3})\b", text_of(content.select_one(".property-row-subtitle")), re.I)
        ceremony = next((b for b in content.select(".col-lg-12.space_bottom") if re.search("cerimonia", text_of(b), re.I)), None)
        strong = ceremony.find_all("strong") if ceremony is not None else []
        place = text_of(strong[0]) if strong else ""
        place_town = text_of(strong[1]) if len(strong) > 1 else ""
        rosary = text_of(content.select_one("#frase_footer"))

        push(
            f"#idd-{idd[1]}" if idd else f"#item-{index}",
            title,
            funeral_date,
            attr_of(row, ".property-row-picture img", "src"),
            detail_body_text=body,
            town_hint=town_hint,
            details={
                "anni": int(age[1]) if age else None,
                "data_funerale": funeral_date,
                "ora_funerale": _time_from_ceremony_text(body),
                "luogo_funerale": normalize_text(f"{place} di {place_town}" if place_town else place) or None,
                "rosario": rosary if re.search("rosario", rosary, re.I) else None,
            },
        )


def parse_listing(soup, source, max_items):
    entries = []
    known = set()

    def push(link, title, date_hint, image, **extra):
        url = absolute_url(source["list_url"], link)
        title = normalize_text(title)
        if not url or not title or url in known:
            return
        known.add(url)
        entries.append(
            {
                "url": url,
                "title": title,
                "list_date_hint": normalize_text(date_hint),
                "list_image_url": absolute_url(source["list_url"], image) if image else None,
                **extra,
            }
        )

    rule = source.get("rule")
    if rule:
        (_parse_title_links if "title_selector" in rule else _parse_standard_links)(soup, rule, push)
    if source.get("type") == "necrologieonline":
        _parse_necrologieonline(soup, push)
    return entries[:max_items]


# --- Dettaglio ----------------------------------------------------------------


def extract_best_title(soup, fallback):
    og = soup.select_one("meta[property='og:title']")
    candidates = [
        text_of(soup.find("h1")),
        text_of(soup.find("h2")),
        normalize_text(og.get("content")) if og is not None else "",
        text_of(soup.find("title")),
        normalize_text(fallback),
    ]
    return next((c for c in candidates if c), "")


def extract_image(soup, prefer_linked):
    # Per siti come Salvador l'epigrafe è un link <a href="...jpg">, non un <img>
    if prefer_linked:
        for link in soup.select("a[href]"):
            if re.search(r"\.(jpg|jpeg|png|webp)(\?.*)?$", link.get("href", ""), re.I):
                return link["href"]
    return (
        attr_of(soup, "meta[property='og:image']", "content")
        or attr_of(soup, "article img", "src")
        or attr_of(soup, "main img", "src")
        or attr_of(soup, "img", "src")
    )


def extract_detail_body(soup, source):
    if source.get("detail_body_selector"):
        selected = normalize_text("".join(e.get_text() for e in soup.select(source["detail_body_selector"])))
        if selected:
            return selected

    raw = text_of(soup.select_one("article, main, .post, .entry-content, body"))
    cutoff = source.get("detail_body_cutoff_regex")
    if cutoff:
        match = cutoff.search(raw)
        if match and match.start() > 0:
            return normalize_text(raw[: match.start()])

    match = BODY_CUTOFF.search(raw)
    return normalize_text(raw[: match.start()]) if match and match.start() > 60 else raw


def name_from_url(url):
    segments = [s for s in urlparse(url).path.split("/") if s]
    clean = normalize_text(re.sub(r"[\-_]+", " ", unquote(segments[-1] if segments else "")))
    if len(clean.split(" ")) < 2:
        return ""
    return " ".join(part.capitalize() for part in clean.split(" "))


def is_old_upload(url, max_age_months):
    match = re.search(r"/wp-content/uploads/(\d{4})/(\d{1,2})/", url or "", re.I)
    if not match or not 1 <= int(match[2]) <= 12:
        return False
    today = date.today()
    age = (today.year * 12 + today.month) - (int(match[1]) * 12 + int(match[2]))
    return age >= 0 and age > (max_age_months or 2)


def is_hidden(item, source):
    return is_older_than_days(item.get("data_funerale"), HIDE_AFTER_DAYS) or is_old_upload(
        item.get("foto"), source.get("wp_uploads_max_age_months")
    )


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def scrape_detail(entry, source, options, ocr_state, ai_state):
    """Ritorna (annuncio, definitivo). definitivo=False: lo scarto va ritentato alla prossima scansione."""
    body = normalize_text(entry.get("detail_body_text"))
    detail_image = None
    title = entry["title"]

    if not body:
        soup = parse_html(fetch_html(entry["url"]))
        extracted_title = extract_best_title(soup, entry["title"])
        title = entry["title"] if is_noise_title(extracted_title) else extracted_title
        selector = source.get("detail_image_selector")
        found = attr_of(soup, selector, "src") if selector else extract_image(soup, source.get("prefer_linked_image"))
        detail_image = absolute_url(entry["url"], found)
        body = extract_detail_body(soup, source)
        soup.decompose()

    person = clean_person_title(title)
    if not person or is_noise_title(person):
        fallback = name_from_url(entry["url"])
        if fallback:
            person = clean_person_title(fallback)
    if is_noise_title(person or title):
        return None, True

    towns = options["towns"]
    image = entry.get("list_image_url") or detail_image
    old_upload = is_old_upload(image, source.get("wp_uploads_max_age_months"))
    hint_key = normalize_for_match(entry.get("town_hint"))
    town_hint = next((t for t in towns if hint_key and normalize_for_match(t) == hint_key), None)
    town = town_hint if source.get("structured_town_only") else town_hint or find_town(f"{person or title} {body}", towns)

    if source.get("funeral_date_list_hint_first"):
        funeral_date = entry["list_date_hint"] or extract_funeral_date(body) or None
    else:
        funeral_date = extract_funeral_date(body) or entry["list_date_hint"] or None

    required = bool(source.get("ocr_required"))
    wants_ocr = (
        (options.get("enable_ocr") or required)
        and source.get("ocr_eligible")
        and not old_upload
        and (required or not options.get("ocr_only_when_missing") or not town or not funeral_date)
    )
    ocr = None
    retry_later = False
    if wants_ocr:
        # Limite unico per tutta la scansione, valido anche per le sorgenti con OCR obbligatorio.
        if ocr_state["used"] >= options["ocr_max_items_per_run"]:
            retry_later = True
        else:
            try:
                ocr_state["used"] += 1
                ocr = run_ocr_from_image(image, towns)
                if ocr is None:
                    ocr_state["used"] -= 1
            except Exception as error:
                retry_later = True
                logging.warning("[ocr] Errore OCR su %s: %s", entry["url"], error)

    if ocr:
        if ocr["town"] and (source.get("ocr_primary_town") or not town):
            town = ocr["town"]
        if ocr["funeral_date"] and (source.get("ocr_primary_funeral_date") or not funeral_date):
            funeral_date = ocr["funeral_date"]

    if (required and not ocr) or not town:
        return None, not retry_later

    ai_input = (ocr and ocr["text"]) or body
    extracted = extract_announcement_details(ai_input, options, ai_state) if ai_input else {"ai_used": False}
    details = entry.get("details") or {}
    funeral_date = higher_date(funeral_date, details.get("data_funerale"), extracted.get("data_funerale"))
    place = extracted.get("luogo_funerale") or details.get("luogo_funerale")
    place_town = find_town(place, towns)
    if place_town:
        town = place_town

    full_name = person or title
    first, last = split_name(re.sub(r"\s+-\s+.*$", "", full_name))
    if source.get("swap_first_last_name"):  # Zanette pubblica "Cognome Nome"
        first, last = last, first

    downloaded_at = _now_iso()
    return {
        "id": f"{source['id']}:{entry['url']}",
        "source": source["label"],
        "source_id": source["id"],
        "source_url": source["list_url"],
        "obituary_url": entry["url"],
        "full_name": full_name,
        "nome": first,
        "cognome": last,
        "foto": image,
        "paese": town,
        "data_funerale": funeral_date,
        "ora_funerale": extracted.get("ora_funerale") or details.get("ora_funerale"),
        "anni": extracted.get("anni") or details.get("anni"),
        "parenti": extracted.get("parenti") or details.get("parenti"),
        "luogo_funerale": place,
        "rosario": extracted.get("rosario") or details.get("rosario"),
        "ai_used": extracted.get("ai_used", False),
        "ocr_used": bool(ocr),
        "ocr_confidence": ocr["confidence"] if ocr else None,
        "hidden_old": is_older_than_days(funeral_date, HIDE_AFTER_DAYS) or old_upload,
        "downloaded_at": downloaded_at,
        "scraped_at": downloaded_at,
    }, True


# --- Scansione ----------------------------------------------------------------


def new_run_state():
    return {"ocr": {"used": 0}, "ai": {"used": 0, "auth_failed": False}}


def scrape_source(source, options, existing_items, run_state, on_progress=None, on_listing=None):
    try:
        soup = parse_html(fetch_html(source["list_url"]))
        entries = parse_listing(soup, source, options["max_items_per_source"])
        soup.decompose()
        if on_listing:
            on_listing([e["url"] for e in entries])
    except Exception as error:
        logging.error("[scraper] Errore sorgente %s: %s", source["label"], error)
        return None  # diverso da "nessun annuncio": i dati precedenti vanno conservati

    existing = {i["id"]: i for i in existing_items or [] if i.get("id") and i.get("source_id") == source["id"]}
    signature = seen.signature(options)
    results = []

    for position, entry in enumerate(entries, 1):
        entry_id = f"{source['id']}:{entry['url']}"
        item = existing.get(entry_id)
        detail = None
        reprocess = bool(
            item
            and source.get("reprocess_when_name_noisy")
            and (is_noise_title(item.get("full_name")) or not item.get("nome") or not item.get("cognome"))
        )

        if item and not reprocess:
            detail = {**item, "hidden_old": is_hidden(item, source), "downloaded_at": item.get("downloaded_at") or item.get("scraped_at")}
        elif not seen.is_rejected(entry_id, signature):
            try:
                detail, final = scrape_detail(entry, source, options, run_state["ocr"], run_state["ai"])
                if detail is None and final:
                    seen.mark_rejected(entry_id, signature)
            except Exception as error:
                logging.warning("[scraper] Errore dettaglio %s: %s", entry["url"], error)

        if detail:
            results.append(detail)
        if on_progress:
            on_progress(
                {
                    "current": position,
                    "total": len(entries),
                    "title": detail["full_name"] if detail else entry["title"],
                    "count": len(results),
                }
            )

    seen.save()
    return results


def sort_items(items):
    return sorted(items, key=lambda i: date_to_sortable_number(i.get("data_funerale")), reverse=True)
