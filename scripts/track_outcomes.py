"""
Résultats + monitoring (local). À lancer après avoir mis à jour data/applications.csv.
Lit  : data/applications.csv (PRIVÉ, gitignoré), docs/data/matches.json,
       data/offers/raw_jooble.json, data/offers/merge_report.json
Écrit: docs/data/outcomes.json        -> KPI de résultats AGRÉGÉS (aucun nom d'entreprise), publié
       docs/data/monitoring_log.json  -> une ligne par exécution du monitoring, publié
       data/monitoring_state.json     -> mémoire locale (offres déjà vues), gitignoré

Monitoring : 4 vérifications "trigger -> run -> check" (CM4), chacune OK ou ALERTE.
"""
import csv, json, os, time
from datetime import date, datetime, timezone

TRACKER = "data/applications.csv"
MATCHES = "docs/data/matches.json"
RAW_JOOBLE = "data/offers/raw_jooble.json"
MERGE_REPORT = "data/offers/merge_report.json"
STATE = "data/monitoring_state.json"
OUT_OUTCOMES = "docs/data/outcomes.json"
OUT_LOG = "docs/data/monitoring_log.json"

STATUSES = ["envoyee", "relancee", "entretien", "refus", "offre", "sans_reponse"]
ANSWERED = {"entretien", "refus", "offre"}          # l'entreprise a répondu
POSITIVE = {"entretien", "offre"}

# Seuils du monitoring (mes choix, à justifier dans le rapport)
NO_RESPONSE_DAYS = 10        # relancer une candidature sans réponse après 10 jours
STALE_DATA_DAYS = 8          # la collecte est hebdomadaire : > 8 jours = workflow en panne
GOOD_SCORE = 0.4             # "offre bien classée"
MAX_EXTRACTION_ERROR = 0.20  # > 20 % d'offres sans compétence extraite = extraction à revoir


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_tracker():
    if not os.path.exists(TRACKER):
        print(f"{TRACKER} absent -- aucune candidature enregistrée.")
        return []
    rows = []
    with open(TRACKER, encoding="utf-8-sig") as f:
        for i, r in enumerate(csv.DictReader(f), start=2):
            r = {k: (v or "").strip() for k, v in r.items()}
            if r["status"] not in STATUSES:
                print(f"  ligne {i} : statut '{r['status']}' inconnu (attendu : {STATUSES}) -- ignorée")
                continue
            try:
                r["applied_on"] = date.fromisoformat(r["applied_on"])
                r["response_on"] = date.fromisoformat(r["response_on"]) if r["response_on"] else None
                r["score"] = float(r["score"]) if r["score"] else None
            except ValueError as e:
                print(f"  ligne {i} : date ou score invalide ({e}) -- ignorée")
                continue
            rows.append(r)
    return rows


def score_bucket(s):
    if s is None:
        return "inconnu"
    return "fort (>= 0.5)" if s >= 0.5 else "moyen (0.3-0.5)" if s >= 0.3 else "faible (< 0.3)"


def outcome_kpis(apps, today):
    n = len(apps)
    answered = [a for a in apps if a["status"] in ANSWERED]
    positive = [a for a in apps if a["status"] in POSITIVE]
    delays = [(a["response_on"] - a["applied_on"]).days for a in answered if a["response_on"]]

    by_status = {s: sum(1 for a in apps if a["status"] == s) for s in STATUSES}
    by_week = {}
    for a in apps:
        y, w, _ = a["applied_on"].isocalendar()
        by_week[f"{y}-S{w:02d}"] = by_week.get(f"{y}-S{w:02d}", 0) + 1

    # KPI "qualité du ciblage" : le score de mon KPI prédit-il les réponses ?
    by_bucket = {}
    for a in apps:
        b = by_bucket.setdefault(score_bucket(a["score"]), {"applications": 0, "answered": 0, "positive": 0})
        b["applications"] += 1
        b["answered"] += a["status"] in ANSWERED
        b["positive"] += a["status"] in POSITIVE
    for b in by_bucket.values():
        b["response_rate"] = round(b["answered"] / b["applications"], 3)

    scores = [a["score"] for a in apps if a["score"] is not None]
    return {
        "n_applications": n,
        "by_status": by_status,
        "applications_per_week": dict(sorted(by_week.items())),
        "response_rate": round(len(answered) / n, 3) if n else None,
        "positive_rate": round(len(positive) / n, 3) if n else None,
        "median_response_days": sorted(delays)[len(delays) // 2] if delays else None,
        "mean_score_applied": round(sum(scores) / len(scores), 3) if scores else None,
        "by_score_bucket": by_bucket,
        "pending_over_threshold": sum(1 for a in apps if a["status"] in {"envoyee", "relancee"}
                                      and (today - a["applied_on"]).days > NO_RESPONSE_DAYS),
    }


def run_checks(apps, matches, raw, report, today):
    checks = []

    # 1. Candidatures sans réponse depuis trop longtemps -> relancer
    late = [a for a in apps if a["status"] == "envoyee" and (today - a["applied_on"]).days > NO_RESPONSE_DAYS]
    for a in late:   # détail affiché localement uniquement (jamais publié)
        print(f"    à relancer : {a['company']} -- {a['title']} (envoyée le {a['applied_on']})")
    checks.append({"check": f"Candidatures sans réponse > {NO_RESPONSE_DAYS} j",
                   "status": "ALERTE" if late else "OK", "value": len(late)})

    # 2. Fraîcheur des données : le workflow hebdomadaire a-t-il tourné ?
    if raw and raw.get("fetched_at"):
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(raw["fetched_at"].replace("Z", "+00:00"))).days
        checks.append({"check": f"Dernière collecte Jooble il y a <= {STALE_DATA_DAYS} j",
                       "status": "ALERTE" if age > STALE_DATA_DAYS else "OK", "value": age})
    else:
        checks.append({"check": "Dernière collecte Jooble", "status": "ALERTE", "value": None})

    # 3. Nouvelles offres bien classées depuis le dernier passage
    state = load_json(STATE, {"seen_ids": []})
    seen = set(state["seen_ids"])
    offers = (matches or {}).get("offers", [])
    new_good = [o for o in offers if o["id"] not in seen and o["score"] >= GOOD_SCORE]
    checks.append({"check": f"Nouvelles offres avec score >= {GOOD_SCORE}",
                   "status": "ALERTE" if not new_good else "OK", "value": len(new_good)})
    for o in new_good[:5]:
        print(f"    nouvelle offre : {o['score']:.2f}  {o['title']} @ {o['company']}")
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump({"updated_at": today.isoformat(), "seen_ids": sorted(seen | {o["id"] for o in offers})}, f)

    # 4. Qualité de l'extraction IA
    if offers:
        no_skill = sum(1 for o in offers if o.get("n_skills", 0) == 0)
        rate = no_skill / len(offers)
        checks.append({"check": f"Offres sans compétence extraite <= {MAX_EXTRACTION_ERROR:.0%}",
                       "status": "ALERTE" if rate > MAX_EXTRACTION_ERROR else "OK", "value": round(rate, 3)})
    return checks


def main():
    today = date.today()
    apps = load_tracker()
    matches = load_json(MATCHES)
    raw = load_json(RAW_JOOBLE)
    report = load_json(MERGE_REPORT, {})

    kpis = outcome_kpis(apps, today)
    print(f"Candidatures : {kpis['n_applications']} | taux de réponse : {kpis['response_rate']} | "
          f"score moyen des offres visées : {kpis['mean_score_applied']}")

    print("\nMonitoring :")
    checks = run_checks(apps, matches, raw, report, today)
    for c in checks:
        print(f"  [{c['status']:6s}] {c['check']} -> {c['value']}")

    os.makedirs("docs/data", exist_ok=True)
    with open(OUT_OUTCOMES, "w", encoding="utf-8") as f:
        json.dump({"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "thresholds": {"no_response_days": NO_RESPONSE_DAYS, "stale_data_days": STALE_DATA_DAYS,
                                  "good_score": GOOD_SCORE, "max_extraction_error": MAX_EXTRACTION_ERROR},
                   "merge_report": report, **kpis}, f, indent=2, ensure_ascii=False)

    log = load_json(OUT_LOG, [])
    log.append({"run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "checks": checks,
                "n_alerts": sum(c["status"] == "ALERTE" for c in checks)})
    with open(OUT_LOG, "w", encoding="utf-8") as f:
        json.dump(log, f, indent=2, ensure_ascii=False)
    print(f"\nWrote {OUT_OUTCOMES} (agrégés, sans noms) et {OUT_LOG} (exécution n°{len(log)})")


if __name__ == "__main__":
    main()