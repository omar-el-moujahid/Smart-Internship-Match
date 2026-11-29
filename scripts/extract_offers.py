"""
Structuration par IA (local, Ollama) : transforme la description en texte libre de chaque offre
en champs structurés (compétences, missions, expérience, gratification).
Lit  : data/offers/merged_offers.json
Écrit: data/offers/structured_offers.json (gitignoré)

Ajouts par rapport au manuel :
- CACHE : une offre déjà extraite n'est pas renvoyée à l'IA (gain de temps chaque semaine) ;
- une offre dont l'extraction échoue n'arrête plus tout : elle est marquée extraction_error=True
  (-> KPI "santé du pipeline" : taux d'erreur d'extraction) ;
- offres sans description : pas d'appel à l'IA, marquées empty_description=True.
"""
import json, os, sys, time
import requests

OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
MODEL = "qwen3:8b"
IN_PATH = "data/offers/merged_offers.json"
SAVE_EVERY = 10   # sauvegarde toutes les 10 offres : on peut interrompre (Ctrl+C) et reprendre
OUT_PATH = "data/offers/structured_offers.json"

PROMPT_TEMPLATE = """Extract ONLY these things from this job/internship description text
(it may be in French or English).
Return ONLY valid JSON with keys:
- required_skills: array of concrete named tools/technologies/hard skills mentioned (e.g. "Python", "Power BI") -- do not include generic soft skills or the job title
- responsibilities: array of the actual tasks/missions described
- experience_required: a short string quoting the explicit experience requirement stated in the text (e.g. "2 years", "no experience required", "Bac+5", "enrolled in a Master's program"), or null if the text does not explicitly state one. Do NOT infer this from the job title, from words like "Senior"/"Lead" in the title, or from general seniority tone -- only from an actual requirement sentence in the text.
- compensation_mentioned: a short verbatim quote of any salary/compensation/gratification FIGURE explicitly stated in the text (e.g. "75-90k EUR package", "600 euros/mois"), or null if no concrete number is stated anywhere in the text. Read the ENTIRE text, including the end, before concluding there is none.

Do not extract title, company, or location -- those come from elsewhere and are not in this text.
No explanation, just the JSON object.

TEXT:
{text}
"""


def call_ollama(prompt, retries=3, backoff=5):
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.post(
                OLLAMA_URL,
                proxies={"http": None, "https": None},
                json={"model": MODEL, "prompt": prompt, "format": "json", "stream": False, "think": False},
                timeout=(10, 180),
            )
            resp.raise_for_status()
            return json.loads(resp.json()["response"])
        except Exception as e:
            last_error = e
            print(f"  Ollama attempt {attempt}/{retries} failed: {e}")
            if attempt < retries:
                time.sleep(backoff)
    raise RuntimeError(f"Ollama call failed after {retries} attempts") from last_error


def as_list(v):
    """L'IA renvoie parfois une chaîne au lieu d'une liste -> on corrige."""
    if v is None:
        return []
    if isinstance(v, str):
        return [s.strip() for s in v.split(",") if s.strip()]
    return [str(x).strip() for x in v if str(x).strip()]


def save(structured, n_new, n_err, final=False):
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "model": MODEL, "complete": final, "offers": structured}, f, indent=2, ensure_ascii=False)


def main():
    # Option : python scripts/extract_offers.py 5  -> ne traite que 5 NOUVELLES offres (test rapide)
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else None

    with open(IN_PATH, encoding="utf-8") as f:
        merged = json.load(f)

    cache = {}
    if os.path.exists(OUT_PATH):
        with open(OUT_PATH, encoding="utf-8") as f:
            cache = {o["id"]: o for o in json.load(f)["offers"] if not o.get("extraction_error")}

    structured, n_new, n_err = [], 0, 0
    offers = merged["offers"]
    for i, offer in enumerate(offers, 1):
        base = {k: offer.get(k) for k in ("id", "source", "title", "company", "location", "url",
                                          "date_posted", "contract_type", "is_apprenticeship",
                                          "accessible_disability", "publishable")}
        if offer["id"] in cache:
            structured.append({**cache[offer["id"]], **base})
            continue
        if limit is not None and n_new + n_err >= limit:
            continue                      # mode test : on s'arrête après `limit` nouvelles offres

        text = (offer.get("description") or "").strip()
        fields = {"required_skills": [], "responsibilities": [], "experience_required": None,
                  "compensation_mentioned": None, "extraction_error": False,
                  "empty_description": not text, "description_length": len(text)}
        if text:
            t0 = time.time()
            print(f"[{i}/{len(offers)}] {offer['id']} ({offer['source']}): {offer['title']}")
            try:
                ex = call_ollama(PROMPT_TEMPLATE.format(text=text))
                fields.update({
                    "required_skills": as_list(ex.get("required_skills")),
                    "responsibilities": as_list(ex.get("responsibilities")),
                    "experience_required": ex.get("experience_required"),
                    "compensation_mentioned": ex.get("compensation_mentioned"),
                })
                n_new += 1
                print(f"    {time.time() - t0:.0f}s -> {fields['required_skills'][:8]}")
            except RuntimeError as e:
                print(f"  -> extraction impossible : {e}")
                fields["extraction_error"] = True
                n_err += 1
        structured.append({**base, **fields})
        if (n_new + n_err) % SAVE_EVERY == 0:
            save(structured, n_new, n_err)          # sauvegarde intermédiaire

    save(structured, n_new, n_err, final=limit is None)
    print(f"Wrote {OUT_PATH} ({len(structured)} offres : {n_new} nouvelles, "
          f"{len(structured) - n_new - n_err} en cache/ignorées, {n_err} erreurs) -- gitignoré")


if __name__ == "__main__":
    main()