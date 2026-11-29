"""
Source 2 -- Jooble, API REST officielle (proposée par le prof).
Tourne dans GitHub Actions (workflow fetch_offers.yml). Écrit data/offers/raw_jooble.json.

- Requête : POST https://<domaine>/api/<clé> avec un JSON {"keywords", "location", "page"}.
- La clé dépend du pays : une clé demandée sur fr.jooble.org couvre les offres françaises.
- Limite gratuite : 100 requêtes/jour par clé -> on ne fait que MAX_PAGES requêtes par semaine.
- Jooble ne renvoie qu'un EXTRAIT (snippet) de la description, pas le texte complet :
  l'IA trouvera donc moins de compétences que pour France Travail (limite à signaler dans le rapport).
- L'API est faite pour afficher les résultats sur son propre site -> offres publiables.
"""
import json, os, time
import requests

KEYWORDS = "stage informatique"
LOCATION = "France"
MAX_PAGES = 3                         # 3 requêtes = 3 pages (~20 offres/page)
HOSTS = ["fr.jooble.org", "jooble.org"]   # on essaie le domaine français d'abord
OUT_PATH = "data/offers/raw_jooble.json"


def search_page(key, page):
    last_error = None
    for host in HOSTS:
        url = f"https://{host}/api/{key}"
        try:
            resp = requests.post(url, json={"keywords": KEYWORDS, "location": LOCATION, "page": str(page)},
                                 headers={"Content-Type": "application/json"}, timeout=(10, 30))
            print(f"  {host} page {page}: HTTP {resp.status_code}")
            if resp.status_code in (403, 404):     # mauvaise clé pour ce domaine -> domaine suivant
                last_error = RuntimeError(f"HTTP {resp.status_code} on {host}")
                continue
            if resp.status_code == 429:
                raise RuntimeError("Limite journalière Jooble atteinte (HTTP 429)")
            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.RequestException as e:
            last_error = e
            print(f"  {host} failed: {e}")
    raise RuntimeError(f"Jooble inaccessible : {last_error}")


def main():
    key = os.environ.get("JOOBLE_API_KEY")
    if not key:
        print("Jooble : secret JOOBLE_API_KEY absent -- source ignorée.")
        return

    offers, total = [], None
    for page in range(1, MAX_PAGES + 1):
        data = search_page(key, page)
        total = data.get("totalCount", total)
        jobs = data.get("jobs", [])
        offers.extend(jobs)
        if not jobs:
            break
        time.sleep(1)
    # dédoublonnage par id (une offre peut revenir sur deux pages)
    offers = list({str(o.get("id")): o for o in offers}.values())
    print(f"Found {len(offers)} Jooble offers (totalCount annoncé : {total})")

    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "search": {"keywords": KEYWORDS, "location": LOCATION},
                   "total_count": total, "offers": offers}, f, indent=2, ensure_ascii=False)
    print(f"Wrote {OUT_PATH}")
    if offers:
        print("First offer preview:", json.dumps(offers[0], ensure_ascii=False, indent=2)[:600])


if __name__ == "__main__":
    main()
