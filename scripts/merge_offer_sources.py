"""
Structuration (local) : met toutes les sources au MÊME format, puis enlève les doublons.
Lit  : data/offers/raw_offers.json (France Travail), data/offers/raw_jooble.json (Jooble),
       data/offers/jobspy_offers.json (optionnel, scraping, jamais publié)
Écrit: data/offers/merged_offers.json (gitignoré) + data/offers/merge_report.json (stats santé du pipeline)

Format commun d'une offre :
  id, source, title, company, location, description, url, date_posted, contract_type,
  is_apprenticeship, accessible_disability, publishable
"""
import html, json, os, re, time, unicodedata

RAW_FT_PATH = "data/offers/raw_offers.json"
RAW_JOOBLE_PATH = "data/offers/raw_jooble.json"
JOBSPY_PATH = "data/offers/jobspy_offers.json"
MERGED_PATH = "data/offers/merged_offers.json"
REPORT_PATH = "data/offers/merge_report.json"


def load(path):
    if not os.path.exists(path):
        print(f"{path} absent -- source ignorée.")
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def clean_html(text):
    """Jooble renvoie du HTML dans ses extraits (<b>, &nbsp;...) -> texte brut."""
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def normalize_france_travail(raw_offers):
    out = []
    for o in raw_offers:
        out.append({
            "id": f"ft_{o['id']}",
            "source": "france_travail",
            "title": o.get("intitule"),
            "company": (o.get("entreprise") or {}).get("nom"),
            "location": (o.get("lieuTravail") or {}).get("libelle"),
            "description": o.get("description", ""),
            "url": (o.get("origineOffre") or {}).get("urlOrigine")
                   or f"https://candidat.francetravail.fr/offres/recherche/detail/{o['id']}",
            "date_posted": o.get("dateCreation"),
            "contract_type": o.get("typeContratLibelle"),
            "is_apprenticeship": bool(o.get("alternance", False)),
            "accessible_disability": bool(o.get("accessibleTH", False)),
            "publishable": True,          # données publiques officielles
        })
    return out


def normalize_jooble(raw_offers):
    out = []
    for o in raw_offers:
        title = clean_html(o.get("title"))
        out.append({
            "id": f"jooble_{o.get('id')}",
            "source": "jooble",
            "title": title,
            "company": clean_html(o.get("company")) or None,
            "location": clean_html(o.get("location")) or None,
            "description": clean_html(o.get("snippet")),     # EXTRAIT seulement
            "url": o.get("link"),
            "date_posted": o.get("updated"),
            "contract_type": o.get("type") or None,
            "is_apprenticeship": "alternance" in title.lower() or "apprenti" in title.lower(),
            "accessible_disability": False,                  # info non fournie par Jooble
            "publishable": True,          # API officielle faite pour afficher les résultats
        })
    return out


def normalize_jobspy(data):
    return [{**o, "contract_type": "internship", "is_apprenticeship": False,
             "accessible_disability": False, "publishable": False}   # scraping -> jamais publié
            for o in data["offers"]]


def dedup_key(o):
    """Même offre publiée sur deux sources ? -> même titre + même entreprise (sans accents/casse)."""
    def norm(s):
        s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
        return re.sub(r"[^a-z0-9]+", " ", s).strip()
    return (norm(o["title"]), norm(o["company"]))


def main():
    sources = []
    ft = load(RAW_FT_PATH)
    if ft:
        sources += normalize_france_travail(ft["offers"])
    jb = load(RAW_JOOBLE_PATH)
    if jb:
        sources += normalize_jooble(jb["offers"])
    js = load(JOBSPY_PATH)
    if js:
        sources += normalize_jobspy(js)

    per_source = {}
    for o in sources:
        per_source[o["source"]] = per_source.get(o["source"], 0) + 1

    # Dédoublonnage : on garde la 1re version vue (France Travail d'abord : description complète)
    merged, seen, duplicates = [], set(), 0
    for o in sources:
        k = dedup_key(o)
        if k[0] and k in seen:
            duplicates += 1
            continue
        seen.add(k)
        merged.append(o)

    print(f"Par source : {per_source} | doublons retirés : {duplicates} | total : {len(merged)}")
    os.makedirs("data/offers", exist_ok=True)
    with open(MERGED_PATH, "w", encoding="utf-8") as f:
        json.dump({"offers": merged}, f, indent=2, ensure_ascii=False)
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump({"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "offers_per_source": per_source, "duplicates_removed": duplicates,
                   "n_merged": len(merged)}, f, indent=2)
    print(f"Wrote {MERGED_PATH} -- gitignoré, local uniquement")


if __name__ == "__main__":
    main()
