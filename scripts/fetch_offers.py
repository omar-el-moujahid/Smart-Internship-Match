"""
Source 1 -- France Travail, API officielle "Offres d'emploi v2" (OAuth2 client_credentials).
Tourne dans GitHub Actions (workflow fetch_offers.yml). Écrit data/offers/raw_offers.json.

Code du manuel, avec deux ajouts :
- si les secrets ne sont pas définis, le script s'arrête proprement (au lieu de planter),
  pour que le workflow puisse quand même lancer la source Jooble ;
- pagination : récupère jusqu'à MAX_OFFERS offres par tranches de 150 (limite de l'API).
"""
import json, os, sys, time
import requests

TOKEN_URL = "https://entreprise.francetravail.fr/connexion/oauth2/access_token?realm=/partenaire"
SEARCH_URL = "https://api.francetravail.io/partenaire/offresdemploi/v2/offres/search"
REFERENTIEL_CONTRATS_URL = "https://api.francetravail.io/partenaire/offresdemploi/v2/referentiel/typesContrats"
SCOPE = "api_offresdemploiv2 o2dsoffre"

# Recherche : "stage" n'est pas un type de contrat dans cette API -> recherche par mots-clés.
SEARCH_PARAMS = {
    "motsCles": "stage informatique",
    "sort": "1",          # les plus récentes d'abord
}
MAX_OFFERS = 150          # 1 page de 150 ; monter jusqu'à 1150 max (limite de l'API)
OUT_PATH = "data/offers/raw_offers.json"


def get_access_token(client_id, client_secret, retries=4, backoff=5):
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.post(
                TOKEN_URL,
                data={"grant_type": "client_credentials", "client_id": client_id,
                      "client_secret": client_secret, "scope": SCOPE},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=(10, 20),
            )
            resp.raise_for_status()
            return resp.json()["access_token"]
        except requests.exceptions.RequestException as e:
            last_error = e
            print(f"  token attempt {attempt}/{retries} failed: {e}")
            if getattr(e, "response", None) is not None:
                print(f"  response body: {e.response.text[:500]}")
            if attempt < retries:
                time.sleep(backoff * attempt)
    raise RuntimeError(f"Could not obtain access token after {retries} attempts") from last_error


def try_resolve_contract_type_code(token, label_substring="stage"):
    """Best-effort : un code 'stage' existe-t-il dans le référentiel ? (réponse attendue : non)."""
    try:
        resp = requests.get(REFERENTIEL_CONTRATS_URL, headers={"Authorization": f"Bearer {token}"},
                            timeout=(10, 20))
        resp.raise_for_status()
        for t in resp.json():
            if label_substring.lower() in t.get("libelle", "").lower():
                print(f"Resolved '{label_substring}' -> code '{t['code']}'")
                return t["code"]
        print(f"No contract type matches '{label_substring}' -- keyword search only (expected).")
    except requests.exceptions.RequestException as e:
        print(f"Could not fetch referentiel ({e}) -- keyword search only.")
    return None


def search_page(token, start, end, retries=4, backoff=5):
    params = {**SEARCH_PARAMS, "range": f"{start}-{end}"}
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(SEARCH_URL, params=params,
                                headers={"Authorization": f"Bearer {token}"}, timeout=(10, 30))
            print(f"  range {start}-{end}: HTTP {resp.status_code}")
            if resp.status_code == 204:          # aucune offre : succès, corps vide
                return []
            if resp.status_code not in (200, 206):
                resp.raise_for_status()
            return resp.json().get("resultats", [])
        except requests.exceptions.RequestException as e:
            last_error = e
            print(f"  attempt {attempt}/{retries} failed: {e}")
            if getattr(e, "response", None) is not None:
                print(f"  response body: {e.response.text[:500]}")
            if attempt < retries:
                time.sleep(backoff * attempt)
    raise RuntimeError(f"Could not search offers after {retries} attempts") from last_error


def main():
    client_id = os.environ.get("FRANCETRAVAIL_CLIENT_ID")
    client_secret = os.environ.get("FRANCETRAVAIL_CLIENT_SECRET")
    if not client_id or not client_secret:
        print("France Travail : secrets absents -- source ignorée.")
        return

    token = get_access_token(client_id, client_secret)
    code = try_resolve_contract_type_code(token, "stage")
    if code:
        SEARCH_PARAMS["typeContrat"] = code

    offers = []
    for start in range(0, MAX_OFFERS, 150):
        page = search_page(token, start, min(start + 149, MAX_OFFERS - 1))
        offers.extend(page)
        if len(page) < 150:
            break
    print(f"Found {len(offers)} France Travail offers")

    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "search_params": SEARCH_PARAMS, "offers": offers}, f, indent=2, ensure_ascii=False)
    print(f"Wrote {OUT_PATH}")
    if offers:
        print("First offer preview:", json.dumps(offers[0], ensure_ascii=False, indent=2)[:800])


if __name__ == "__main__":
    main()
