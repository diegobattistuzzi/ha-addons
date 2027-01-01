import re


def rx(pattern):
    return re.compile(pattern, re.I)


COMMON_BLOCKED = rx(r"/privacy|/cookie|/contatti|/servizi|/chi-siamo")

SOURCES = [
    {
        "id": "servizi_salvador",
        "label": "Servizi Salvador",
        "list_url": "https://www.servizisalvador.it/necrologi/",
        "rule": {
            "detail_selector": "a[href*='/necrologi/']",
            "skip_if_href_ends_with": "/necrologi/",
            "skip_if_text_matches": rx(r"invia cordoglio"),
            "strip_text_regex": rx(r"\bInvia Cordoglio\b"),
            "strip_leading_date": True,
        },
        "prefer_linked_image": True,
        "ocr_eligible": True,
    },
    {
        "id": "ultimoviaggio",
        "label": "Ultimo Viaggio",
        "list_url": "https://ultimoviaggio.it/necrologi/",
        "rule": {
            "detail_selector": "a",
            "text_prefix_required": rx(r"^Leggi tutto\s+"),
            "strip_text_prefix": rx(r"^Leggi tutto\s+"),
            "skip_date_hint": True,
        },
        "ocr_eligible": True,
    },
    {
        "id": "memorial",
        "label": "Memorial",
        "list_url": "https://www.onoranzefunebrimemorial.it/necrologi/",
        "rule": {"detail_selector": "a[href*='/necrologio/']", "min_title_words": 1, "min_title_length": 4},
        "funeral_date_list_hint_first": True,
        "detail_body_selector": "#obituary-details, #service-details",
    },
    {
        "id": "san_osvaldo",
        "label": "San Osvaldo",
        "list_url": "https://onoranzefunebrisanosvaldo.it/necrologi/",
        "rule": {
            "detail_selector": "h2 a[href], h3 a[href]",
            "skip_list_page_regex": rx(r"/necrologi/?$|/necrologi/page/"),
            "required_host_includes": "onoranzefunebrisanosvaldo.it",
            "blocked_url_regex": rx(r"/contattaci|/servizi|/privacy|/privacy-policy|/gestione-dei-cookie|/category/"),
        },
        "detail_body_cutoff_regex": rx(r"\bO\.?F\.?\s*S\.?\s*Osvaldo\b"),
    },
    {
        "id": "san_pietro_faldon",
        "label": "Onoranze Funebri San Pietro Faldon",
        "list_url": "https://onoranzefunebrisanpietrofaldon.it/elenco-necrologi/",
        "rule": {
            "detail_selector": "h2 a[href*='/necrologi/'], h3 a[href*='/necrologi/']",
            "skip_list_page_regex": rx(r"/elenco-necrologi/?$"),
            "required_host_includes": "onoranzefunebrisanpietrofaldon.it",
            "blocked_url_regex": rx(r"/privacy|/cookie|/contatti|/servizi|/chi-siamo|/cerimonia"),
        },
        "ocr_eligible": True,
        "ocr_required": True,
        # Senza questo si legge il logo nell'intestazione del sito.
        "detail_image_selector": ".image_post img",
        "ocr_primary_town": True,
        "ocr_primary_funeral_date": True,
        "wp_uploads_max_age_months": 2,
        "detail_body_cutoff_regex": rx(r"\bCONTATTACI\b|\bSede di SAN PIETRO DI FELETTO\b|\bPompe Funebri Cappella Maggiore\b"),
    },
    {
        "id": "pfa_san_marco",
        "label": "PFA San Marco",
        "list_url": "https://www.pfasanmarco.it/annunci-funebri/",
        "rule": {"detail_selector": "a[href*='/annuncio/']"},
    },
    {
        "id": "zanette",
        "label": "Onoranze Funebri Zanette",
        "list_url": "https://www.onoranzefunebrizanette.it/necrologi-cordogli-online-cordignano",
        "rule": {
            "detail_selector": ".postArticle a[href], a[data-blog-post-alias][href]",
            "skip_list_page_regex": rx(r"/necrologi-cordogli-online-cordignano/?$"),
            "blocked_url_regex": rx(r"/privacy|/cookie|/contatti|/servizi|/articoli"),
            "card_selector": ".postArticle, article, li, div",
            "list_image_style_selector": ".blogImg",
            "list_image_src_from_style_selector": ".blogImg img",
        },
        "ocr_eligible": True,
        "swap_first_last_name": True,
    },
    {
        "id": "salamon",
        "label": "Pompe Funebri Salamon",
        "list_url": "https://www.pompefunebrisalamon.com/condoglianze-online/",
        "rule": {
            "detail_selector": "h3 a[href*='/condoglianze-online/'], h2 a[href*='/condoglianze-online/']",
            "skip_list_page_regex": rx(r"/condoglianze-online/?$"),
        },
        "prefer_linked_image": True,
        "ocr_eligible": True,
    },
    {
        "id": "lapace_conegliano",
        "label": "Onoranze Funebri La Pace Conegliano",
        "list_url": "https://www.onoranzefunebrilapaceconegliano.com/annunci-funebri/",
        "rule": {
            "detail_selector": "h2 a[href*='/annuncio/'], h3 a[href*='/annuncio/']",
            "skip_list_page_regex": rx(r"/annunci-funebri/?$"),
            "blocked_url_regex": rx(r"/privacy|/cookie|/contatti|/servizi|/storie-di-vita|/socrem-tv"),
        },
        "prefer_linked_image": True,
        "ocr_eligible": True,
        "reprocess_when_name_noisy": True,
    },
    {
        "id": "zanardo",
        "label": "Agenzia Funebre Zanardo",
        "list_url": "https://www.agenziafunebrezanardo.it/condoglianze-online/",
        "rule": {
            "detail_selector": "h3 a[href*='/condoglianze-online/'], h2 a[href*='/condoglianze-online/']",
            "skip_list_page_regex": rx(r"/condoglianze-online/?$"),
        },
        "prefer_linked_image": True,
        "ocr_eligible": True,
    },
    {
        "id": "roman",
        "label": "Onoranze Funebri Roman",
        "list_url": "https://www.ofroman.com/lista-annunci-db.php",
        "rule": {"detail_selector": "a[href*='annuncio-db.php?uuid=']", "card_selector": "article, li, div, section"},
        "ocr_eligible": True,
    },
    {
        "id": "sandrin",
        "label": "Onoranze Funebri Sandrin",
        "list_url": "https://www.onoranzefunebrisandrin.com/necrologi/",
        "rule": {
            "detail_selector": "h2 a[href]",
            "skip_list_page_regex": rx(r"/necrologi/?$"),
            "blocked_url_regex": rx(r"/privacy|/(cookie|contatti|servizi|chi-siamo|pubblicazione)"),
            "card_selector": "article, .post, li, div",
            "list_image_src_selector": "img",
        },
        "ocr_eligible": True,
    },
    {
        "id": "boscaia",
        "label": "Onoranze Funebri Boscaia",
        "list_url": "https://boscaia.com/epigrafi.php",
        "rule": {
            "title_selector": "h3",
            "link_text_match": rx(r"vedi epigrafe"),
            "link_href_must_match": rx(r"/\d+\.html"),
            "link_search_depth": 2,
            "list_image_src_selector": "img",
        },
        "ocr_eligible": True,
    },
    {
        "id": "pederiva",
        "label": "Onoranze Funebri Pederiva",
        "list_url": "https://www.onoranzefunebripederiva.com/necrologi/",
        "rule": {
            "detail_selector": "a[href]",
            "required_host_includes": "onoranzefunebripederiva.com",
            "skip_list_page_regex": rx(r"/necrologi/?$"),
            "blocked_url_regex": rx(r"/(?:chi-siamo|dove-siamo|contatti|privacy|cookie|servizi|le-memorie)"),
            "list_image_src_selector": "img",
        },
        "ocr_eligible": True,
    },
    {
        "id": "denadai",
        "label": "Onoranze Funebri De Nadai",
        "list_url": "https://denadaionoranzefunebri.com/necrologi/",
        "rule": {
            "detail_selector": "a[href*='/necrologi/']",
            "skip_list_page_regex": rx(r"/necrologi/?(?:page/\d+/?)?$"),
            "blocked_url_regex": COMMON_BLOCKED,
        },
        "ocr_eligible": True,
    },
    {
        "id": "cof_treviso",
        "label": "Casa Funeraria COF Treviso",
        "list_url": "https://www.casafunerariacof.it/necrologi/",
        "rule": {
            "detail_selector": "a[href*='/necrologio/']",
            "skip_list_page_regex": rx(r"/necrologi/?(?:page/\d+/?)?$"),
            "blocked_url_regex": COMMON_BLOCKED,
        },
        "ocr_eligible": True,
    },
    {
        "id": "sat_sacile",
        "label": "Onoranze Funebri SAT",
        "list_url": "https://onoranzefunebrisat.it/necrologi/",
        "rule": {
            "detail_selector": "h6 a[href*='/necrologi/']",
            "skip_list_page_regex": rx(r"/necrologi/?$"),
            "blocked_url_regex": COMMON_BLOCKED,
            "card_selector": ".necrologio-card, article, li, div",
            "list_image_src_selector": "img",
        },
        "ocr_eligible": True,
    },
    {
        "id": "lamemoria_conegliano",
        "label": "Onoranze Funebri La Memoria Conegliano",
        "list_url": "https://onoranzefunebrilamemoria.it/necrologi/",
        "rule": {
            "title_selector": "h6",
            "link_text_match": rx(r"leggi di pi"),
            "link_href_must_match": rx(r"/necrologi/"),
            "skip_list_page_regex": rx(r"/necrologi/?$"),
            "blocked_url_regex": rx(r"/privacy|/cookie|/contatti|/servizi"),
            "link_search_depth": 1,
        },
    },
    {
        "id": "sanmarco_vv",
        "label": "Onoranze Funebri San Marco Vittorio Veneto",
        "list_url": "https://onoranzefunebrisanmarco.com/condoglianze/",
        "rule": {
            "detail_selector": "h3 a[href*='/condoglianze/']",
            "skip_list_page_regex": rx(r"/condoglianze/?$"),
            "blocked_url_regex": rx(r"/privacy|/cookie|/contatti|/chi-siamo|/fiori|/servizi"),
        },
        "ocr_eligible": True,
    },
    {
        "id": "necrologieonline_tarzo",
        "label": "NecrologieOnline Tarzo",
        "list_url": "https://www.necrologieonline.org/necrologie.php?ido=52",
        "type": "necrologieonline",
        "structured_town_only": True,
    },
    {
        "id": "ofdassie",
        "label": "Onoranze Funebri D'Assie",
        "list_url": "https://www.ofdassie.com/necrologi/",
        "rule": {
            "detail_selector": ".all-necrologi .necrologio-single-content > a[href*='/necrologio/']",
            "skip_list_page_regex": rx(r"/necrologi/?(?:\?.*)?$"),
            "required_host_includes": "www.ofdassie.com",
            "card_selector": ".necrologio-single, .col-lg-4, article, li, div",
        },
        "ocr_eligible": True,
    },
]

SOURCES_BY_ID = {source["id"]: source for source in SOURCES}
