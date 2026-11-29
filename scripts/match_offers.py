"""
KPI de correspondance (local) : compare chaque offre à mon profil (data/profile/my_skills.csv).
Lit  : data/offers/structured_offers.json
Écrit: data/offers/matches_all_local.json (toutes sources, gitignoré)
       docs/data/matches.json             (sources publiables seulement, publié sur GitHub Pages)

==> La partie à concevoir soi-même est score_offer() et sa normalisation (voir les commentaires).
"""
import csv, json, os, re, time, unicodedata

# ---------------------------------------------------------------------------
# 1) NORMALISATION : rendre comparables deux écritures de la même compétence
# ---------------------------------------------------------------------------
# Problème réel (manuel) : l'IA écrit "Computer vision" dans une offre, "computer vision" dans une
# autre ; les offres écrivent "PowerBI", "Python 3", "React.js", "Apprentissage automatique"...
# Une comparaison exacte de chaînes sous-compte les correspondances à chaque fois.

def norm(s):
    """'Power BI' / 'powerbi' / 'POWER-BI' -> 'power bi' ; 'React.js' -> 'reactjs' ; garde # et + (C#, C++)."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    s = s.replace(".", "")                        # react.js -> reactjs, node.js -> nodejs
    s = re.sub(r"[^a-z0-9#+]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()

# Synonymes : écriture rencontrée dans une offre (normalisée) -> nom EXACT dans my_skills.csv.
# Liste volontairement courte et explicable : chaque ligne est un choix que je peux justifier.
SYNONYMS = {
    "powerbi": "Power BI", "power bi desktop": "Power BI",
    "apprentissage automatique": "Machine Learning", "ml": "Machine Learning",
    "machine learning": "Machine Learning",
    "apprentissage profond": "Deep Learning", "deep learning": "Deep Learning",
    "reseaux de neurones": "Deep Learning",
    "llm": "LLM", "llms": "LLM", "large language models": "LLM", "ia generative": "LLM",
    "genai": "LLM", "generative ai": "LLM", "intelligence artificielle generative": "LLM",
    "rag": "RAG", "retrieval augmented generation": "RAG",
    "spring": "Spring Boot", "springboot": "Spring Boot",
    "reactjs": "React", "react js": "React", "nextjs": "Next.js",
    "postgres": "PostgreSQL", "postgresql": "PostgreSQL",
    "rest": "API REST", "api rest": "API REST", "restful": "API REST", "api restful": "API REST",
    "rest api": "API REST", "rest apis": "API REST", "api": "API REST", "apis": "API REST",
    "aspnet": "ASP.NET Core", "aspnet core": "ASP.NET Core", "net core": "ASP.NET Core",
    "sklearn": "scikit-learn", "scikit learn": "scikit-learn",
    "ci cd": "GitHub Actions", "github": "Git", "gitlab": "Git",
    "anglais": "Anglais", "english": "Anglais",
    "talend": "ETL", "airflow": "ETL", "apache airflow": "ETL",
    "oracle database": "Oracle", "microsoft azure": "Azure",
    "scrum": "Agile", "kanban": "Agile", "methodes agiles": "Agile",
}

_display = {}   # même compétence manquante -> toujours le même libellé (évite "Computer vision"/"computer vision")


def canonical(skill, profile_norm):
    """Renvoie (nom_du_profil ou None, clé normalisée)."""
    n = norm(skill)
    if not n:
        return None, n
    if n in profile_norm:                       # 1. égalité après normalisation
        return profile_norm[n], n
    if n in SYNONYMS and SYNONYMS[n] in profile_norm.values():   # 2. synonyme connu
        return SYNONYMS[n], n
    # 3. la compétence du profil apparaît comme MOT ENTIER dans celle de l'offre :
    #    "Python 3" -> Python, "SQL Server" -> SQL ; mais "JavaScript" ne donne PAS Java
    #    (on préfère le nom de profil le plus long : "Spring Boot" avant "Spring")
    for pn in sorted(profile_norm, key=len, reverse=True):
        if re.search(rf"(?<![a-z0-9#+]){re.escape(pn)}(?![a-z0-9#+])", n):
            return profile_norm[pn], n
    return None, n


# ---------------------------------------------------------------------------
# 2) LE KPI
# ---------------------------------------------------------------------------
PRIOR = 1   # "pénalité de prudence" : voir score ci-dessous


def score_offer(profile, required_skills):
    """
    coverage = part des compétences demandées que je couvre (0 à 1)
               -> "quelle part de l'offre je sais déjà faire ?"
    score    = somme des (niveau/5) des compétences couvertes / (nb demandées + PRIOR)
               -> comme coverage, mais :
                  a) pondéré par MON niveau : couvrir Python niveau 5 vaut plus que Tableau niveau 2 ;
                  b) prudent : une offre où l'IA n'a trouvé qu'1 compétence (que j'ai) ne doit pas
                     battre une offre où je couvre 6 compétences sur 7. Le "+ PRIOR" agit comme une
                     compétence inconnue supplémentaire : peu d'informations -> score plus bas.
               Toujours entre 0 et 1, plus haut = meilleure correspondance.
    matched  = noms EXACTS de mon profil (draft_cv.py y cherche mes preuves)
    gaps     = compétences demandées que je n'ai pas (libellé harmonisé)
    """
    profile_norm = {norm(k): k for k in profile}
    matched, gaps, seen = [], [], set()
    for skill in required_skills or []:
        prof_name, key = canonical(skill, profile_norm)
        uniq = prof_name or key
        if not key or uniq in seen:             # vide ou doublon (même compétence écrite 2 fois)
            continue
        seen.add(uniq)
        if prof_name:
            matched.append(prof_name)
        else:
            gaps.append(_display.setdefault(key, str(skill).strip()))

    n = len(matched) + len(gaps)
    if n == 0:                                   # rien d'extrait : on ne peut pas juger
        return {"score": 0.0, "coverage": 0.0, "matched": [], "gaps": [], "n_skills": 0}
    weighted = sum(profile[s]["level"] / 5 for s in matched)
    return {
        "score": round(weighted / (n + PRIOR), 4),
        "coverage": round(len(matched) / n, 4),
        "matched": matched,
        "gaps": gaps,
        "n_skills": n,
    }


# ---------------------------------------------------------------------------
# 3) PLOMBERIE (manuel) + indicateurs de santé du pipeline
# ---------------------------------------------------------------------------
def load_profile(path="data/profile/my_skills.csv"):
    profile = {}
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            profile[row["skill"]] = {"level": int(row["level"]), "evidence": row["evidence"]}
    return profile


def build_output(results, profile):
    gap_counts, matched_counts, per_source = {}, {}, {}
    for r in results:
        for g in r["gaps"]:
            gap_counts[g] = gap_counts.get(g, 0) + 1
        for s in r["matched"]:
            matched_counts[s] = matched_counts.get(s, 0) + 1
        per_source[r["source"]] = per_source.get(r["source"], 0) + 1
    top_gaps = sorted(gap_counts.items(), key=lambda kv: kv[1], reverse=True)[:10]
    top_matched = sorted(matched_counts.items(), key=lambda kv: kv[1], reverse=True)[:10]
    n = len(results)
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "n_offers": n,
        "offers": results,
        "top_skill_gaps": [{"skill": s, "count": c} for s, c in top_gaps],
        "top_matched_skills": [{"skill": s, "count": c, "level": profile[s]["level"]} for s, c in top_matched],
        "n_offers_with_compensation": sum(1 for r in results if r.get("compensation_mentioned")),
        # Santé du pipeline
        "pipeline_health": {
            "offers_per_source": per_source,
            "n_extraction_errors": sum(1 for r in results if r.get("extraction_error")),
            "n_empty_description": sum(1 for r in results if r.get("empty_description")),
            "n_no_skill_extracted": sum(1 for r in results if r.get("n_skills", 0) == 0),
        },
    }


def main():
    profile = load_profile()
    with open("data/offers/structured_offers.json", encoding="utf-8") as f:
        data = json.load(f)

    results = [{**o, **score_offer(profile, o.get("required_skills", []))} for o in data["offers"]]
    results.sort(key=lambda r: r["score"], reverse=True)
    for r in results[:25]:
        print(f"  {r['score']:.3f}  cov {r['coverage']:.0%}  {r['title']} @ {r['company']} "
              f"({r['source']})  gaps: {r['gaps'][:5]}")

    os.makedirs("data/offers", exist_ok=True)
    with open("data/offers/matches_all_local.json", "w", encoding="utf-8") as f:
        json.dump(build_output(results, profile), f, indent=2, ensure_ascii=False)
    print(f"Wrote data/offers/matches_all_local.json ({len(results)} offres) -- gitignoré")

    public = [r for r in results if r.get("publishable", False)]
    os.makedirs("docs/data", exist_ok=True)
    with open("docs/data/matches.json", "w", encoding="utf-8") as f:
        json.dump(build_output(public, profile), f, indent=2, ensure_ascii=False)
    print(f"Wrote docs/data/matches.json ({len(public)} of {len(results)} offres publiables)")


if __name__ == "__main__":
    main()
