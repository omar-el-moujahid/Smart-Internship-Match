"""
Action (local, Ollama) : brouillon du paragraphe d'accroche d'une lettre de motivation
pour mes TOP_N meilleures offres. N'utilise QUE mes preuves (colonne evidence de my_skills.csv).
Écrit dans output/cv_drafts/ (gitignoré -- jamais publié). À RELIRE avant toute utilisation.
"""
import csv, json, os, re, time
import requests

OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
MODEL = "qwen3:8b"
TOP_N = 3
MIN_COVERAGE = 0.3

PROMPT_TEMPLATE = """Tu es un(e) assistant(e) de redaction. Redige UNIQUEMENT le paragraphe
d'accroche (3-4 phrases) d'une lettre de motivation en francais, pour l'offre suivante, en
mettant en avant UNIQUEMENT les competences du candidat qui correspondent reellement a l'offre.

Candidat: etudiant ingenieur en derniere annee (ENSIM, Le Mans), PAS encore diplome,
a la recherche d'un stage.
Offre: {title} chez {company}
Missions: {responsibilities}
Competences requises correspondantes chez le candidat: {matched_skills}
Preuves concretes du candidat: {evidence}

Regles strictes :
- N'utilise QUE les faits presents dans "Preuves concretes". N'invente aucune experience,
  aucun diplome, aucun chiffre.
- N'ajoute AUCUNE qualite personnelle (autonomie, rigueur, travail d'equipe, passion...)
  qui n'est pas dans les preuves.
- Relie au moins une preuve a une mission ou au titre de l'offre.
- Style : direct, concret, pas de formules creuses ("parfaitement", "dynamique", "passionne").
"""


def load_profile(path="data/profile/my_skills.csv"):
    with open(path, encoding="utf-8") as f:
        return {row["skill"]: row["evidence"] for row in csv.DictReader(f)}


def call_ollama(prompt, retries=3, backoff=5):
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.post(
                OLLAMA_URL,
                proxies={"http": None, "https": None},
                json={"model": MODEL, "prompt": prompt, "stream": False, "think": False},
                timeout=(10, 300),
            )
            resp.raise_for_status()
            text = resp.json()["response"]
            return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()   # sécurité qwen3
        except Exception as e:
            last_error = e
            print(f"  Ollama attempt {attempt}/{retries} failed: {e}")
            if attempt < retries:
                time.sleep(backoff)
    raise RuntimeError(f"Ollama unreachable after {retries} attempts") from last_error


def main():
    profile = load_profile()
    with open("data/offers/matches_all_local.json", encoding="utf-8") as f:
        data = json.load(f)

    candidates = [o for o in data["offers"] if o["coverage"] >= MIN_COVERAGE][:TOP_N]
    print(f"Brouillons pour {len(candidates)} des {data['n_offers']} offres "
          f"(coverage >= {MIN_COVERAGE:.0%}, top {TOP_N})")

    os.makedirs("output/cv_drafts", exist_ok=True)
    for offer in candidates:
        evidence = {s: profile[s] for s in offer["matched"] if s in profile}
        prompt = PROMPT_TEMPLATE.format(
            title=offer["title"], company=offer["company"] or "cette entreprise",
            responsibilities=", ".join(offer["responsibilities"]) or "non précisées",
            matched_skills=", ".join(offer["matched"]),
            evidence=json.dumps(evidence, ensure_ascii=False),
        )
        print(f"  Rédaction : {offer['title']} @ {offer['company']}...")
        paragraph = call_ollama(prompt)
        out_path = f"output/cv_drafts/offer_{offer['id']}.txt"
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(f"Offre : {offer['title']} @ {offer['company']}\nLien : {offer.get('url')}\n"
                    f"Compétences utilisées : {', '.join(offer['matched'])}\n\n{paragraph}\n")
        print(f"    -> {out_path}")

    print("\nRappel : output/cv_drafts/ est gitignoré -- relis et corrige chaque brouillon, "
          "ne le publie jamais.")


if __name__ == "__main__":
    main()
