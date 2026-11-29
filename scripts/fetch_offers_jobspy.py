"""
Source optionnelle (Step 11b) -- scraping avec python-jobspy, LOCAL UNIQUEMENT.
Tous les sites supportés par jobspy, limités à la France.
⚠️ LinkedIn et Google sont inclus ici, contrairement à la recommandation du manuel
   (risque juridique plus élevé) : choix assumé, à justifier dans le rapport.
Les données restent gitignorées et ne sont jamais publiées (publishable=False dans le merge).
"""
import json, os, time
import pandas as pd
from jobspy import scrape_jobs

SITES = ["indeed", "hellowork", "glassdoor", "linkedin", "google",
         "zip_recruiter", "bayt", "naukri", "bdjobs", "seek"]
SEARCH_TERM = "stage informatique"
LOCATION = "France"
COUNTRY = "France"          # pays pour Indeed et Glassdoor
RESULTS_WANTED = 30         # par site
HOURS_OLD = 336             # 14 derniers jours
OUT_PATH = "data/offers/jobspy_offers.json"


def safe(row, key, default=None):
    # NaN est "vrai" en Python : pd.notna() est le bon test pour une case vide
    v = row.get(key)
    return v if pd.notna(v) else default


def is_internship(row):
    """Stage si jobspy le classe 'internship' OU si le titre le dit."""
    job_type = str(safe(row, "job_type", "")).lower()
    title = str(safe(row, "title", "")).lower()
    return ("internship" in job_type
            or any(w in title for w in ["stage", "stagiaire", "intern", "internship"]))


def scrape_one(site):
    """Un site à la fois : si l'un plante, les autres continuent."""
    try:
        jobs = scrape_jobs(
            site_name=[site],
            search_term=SEARCH_TERM,
            google_search_term=f"{SEARCH_TERM} {LOCATION}",   # Google a besoin de sa propre recherche
            location=LOCATION,
            country_indeed=COUNTRY,
            results_wanted=RESULTS_WANTED,
            hours_old=HOURS_OLD,
            linkedin_fetch_description=(site == "linkedin"),   # sinon LinkedIn n'a pas de description
        )
        print(f"  {site:14s} : {len(jobs)} résultats")
        return jobs, None
    except Exception as e:
        print(f"  {site:14s} : ÉCHEC ({str(e)[:120]})")
        return None, str(e)[:300]


def main():
    print(f"Scraping {len(SITES)} sites pour '{SEARCH_TERM}' en {LOCATION}...")
    frames, report = [], {}
    for site in SITES:
        jobs, error = scrape_one(site)
        if jobs is not None and len(jobs):
            frames.append(jobs)
        report[site] = {"raw": 0 if jobs is None else len(jobs), "error": error}
        time.sleep(2)   # pause entre deux sites

    if not frames:
        print("Aucun résultat sur aucun site.")
        return
    all_jobs = pd.concat(frames, ignore_index=True)

    offers = []
    for _, row in all_jobs.iterrows():
        if not is_internship(row):
            continue
        offers.append({
            "id": f"jobspy_{safe(row, 'site')}_{safe(row, 'id')}",
            "source": safe(row, "site"),
            "title": safe(row, "title"),
            "company": safe(row, "company"),
            "location": safe(row, "location"),
            "description": safe(row, "description", ""),
            "url": safe(row, "job_url"),
            "date_posted": str(safe(row, "date_posted")) if safe(row, "date_posted") else None,
        })
    for o in offers:
        report.setdefault(o["source"], {}).setdefault("internships", 0)
        report[o["source"]]["internships"] += 1

    print(f"\n{len(all_jobs)} résultats bruts -> {len(offers)} stages gardés")
    for site, r in report.items():
        print(f"  {site:14s} brut={r.get('raw', 0):3d}  stages={r.get('internships', 0):3d}"
              f"{'  ERREUR' if r.get('error') else ''}")

    os.makedirs("data/offers", exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "search": {"term": SEARCH_TERM, "location": LOCATION, "sites": SITES},
                   "report": report, "offers": offers}, f, indent=2, ensure_ascii=False)
    print(f"Wrote {OUT_PATH} ({len(offers)} offres) -- gitignoré, local uniquement")


if __name__ == "__main__":
    main()