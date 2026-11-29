# Smart Internship Match

Système personnel d'aide à la décision pour ma recherche de stage — Projet 1, Business Intelligence (ENSIM 5A).

Le pipeline **collecte** de vraies offres de stage, les **structure** avec une IA locale, les **compare** à mes
compétences, m'aide à **agir** (prioriser les offres, rédiger des lettres) et **suit** les résultats de mes candidatures.

🔗 **Dashboard :** https://omar-el-moujahid.github.io/Smart-Internship-Match/dashboard.html
🔗 **Vérification des données :** https://omar-el-moujahid.github.io/Smart-Internship-Match/

---

## Architecture

```
  GitHub Actions (chaque lundi)                     Mon PC (local)
  ─────────────────────────────                     ──────────────────────────────────────────────
  fetch_offers_jooble.py ──► raw_jooble.json ─┐
                                              ├──► merge_offer_sources.py ──► merged_offers.json
  fetch_offers_jobspy.py ──► jobspy_offers.json ┘          (format commun + dédoublonnage)
  (optionnel, local uniquement)                                      │
                                                                     ▼
                                                   extract_offers.py (Ollama, qwen3:8b)
                                                                     │  structured_offers.json
                                                                     ▼
                                   my_skills.csv ──► match_offers.py (score_offer = mon KPI)
                                                                     │
                                            ┌────────────────────────┼─────────────────────────┐
                                            ▼                        ▼                         ▼
                              matches_all_local.json      docs/data/matches.json        draft_cv.py
                              (toutes sources, privé)     (publiable, en ligne)         (brouillons privés)
                                                                     │
                      applications.csv ──► track_outcomes.py ──► outcomes.json + monitoring_log.json
                      (mon suivi, privé)                                     │
                                                                             ▼
                                                                   docs/dashboard.html
```

## Structure du dépôt

```
.github/workflows/fetch_offers.yml   collecte hebdomadaire (Jooble)
data/profile/my_skills.csv           mes compétences : skill, level (1-5), evidence
data/offers/raw_jooble.json          offres brutes Jooble (publiables, versionnées)
data/offers/merge_report.json        statistiques de collecte (comptes par source)
scripts/
  fetch_offers_jooble.py             acquisition — API REST officielle Jooble
  fetch_offers_jobspy.py             acquisition optionnelle — scraping, LOCAL uniquement
  merge_offer_sources.py             structuration — schéma commun, nettoyage HTML, dédoublonnage
  extract_offers.py                  structuration IA — compétences, missions, expérience, gratification
  match_offers.py                    KPI de correspondance (score_offer)
  draft_cv.py                        brouillons de paragraphes de lettre de motivation
  track_outcomes.py                  KPI de résultats + monitoring
  run_local.py                       lance merge → extract → match → draft dans l'ordre
docs/
  index.html                         page de vérification (JSON brut)
  dashboard.html                     tableau de bord d'aide à la décision
  data/                              matches.json, outcomes.json, monitoring_log.json (publiés)
```

Fichiers **privés** (dans `.gitignore`, jamais publiés) : `merged_offers.json`, `structured_offers.json`,
`matches_all_local.json`, `jobspy_offers.json`, `data/applications.csv`, `data/monitoring_state.json`, `output/cv_drafts/`.

---

## Utilisation

### Prérequis
- Python 3.10+ : `pip install requests pandas python-jobspy`
- [Ollama](https://ollama.com) avec le modèle : `ollama pull qwen3:8b`
- Secret GitHub `JOOBLE_API_KEY` (Settings → Secrets and variables → Actions)
- Workflows autorisés en écriture (Settings → Actions → General → Read and write permissions)

### Chaque semaine
```bash
git pull                                   # offres collectées lundi par GitHub Actions
python scripts/fetch_offers_jobspy.py      # optionnel : source locale supplémentaire
python scripts/run_local.py                # fusion → extraction IA → score → brouillons
# relire et corriger les brouillons dans output/cv_drafts/, puis mettre à jour data/applications.csv
python scripts/track_outcomes.py           # KPI de résultats + monitoring
git add docs/data && git commit -m "Update data" && git push
```

Tests rapides de l'extraction : `python scripts/extract_offers.py 5` (5 offres) ou
`python scripts/extract_offers.py 5 linkedin` (5 offres d'une source).

---

## Choix de conception

### Sources de données
| Source | Type | Publiée ? | Raison |
|---|---|---|---|
| **Jooble** | API REST officielle (clé gratuite, 100 req/jour) | ✅ oui | API conçue pour afficher ses résultats ; agrège de nombreux sites |
| **jobspy** (Indeed, HelloWork, Glassdoor, LinkedIn…) | scraping, local uniquement | ❌ jamais | CGU de ces plateformes interdisant le scraping : usage personnel seulement, `publishable = false` |

France Travail (prévu par le manuel) n'est pas utilisé : la source retenue est Jooble, proposée en cours.

### L'IA, seulement là où elle apporte quelque chose (CM5)
- **Extraction** : transformer une description en texte libre en liste de compétences. Consigne stricte
  (outils nommés uniquement, `null` plutôt qu'inventer), exemple *few-shot*, titre transmis, filtre des mots
  génériques après l'IA (les rejets sont conservés pour mesurer les erreurs), cache et sauvegardes intermédiaires.
- **Rédaction** : paragraphe d'accroche ancré uniquement sur mes preuves (`evidence`), statut du candidat précisé,
  qualités non prouvées interdites. **Chaque brouillon est relu et corrigé à la main.**
- **Suivi des candidatures** : saisi par moi uniquement, jamais par l'IA.

### Le KPI de correspondance — `score_offer` (CM2)
1. **Normalisation** : accents, casse, ponctuation (`PowerBI` = `Power BI`, `Computer vision` = `computer vision`).
2. **Synonymes** FR/EN courts et justifiables (`apprentissage automatique` → Machine Learning).
3. **Mot entier** : `Python 3` → Python, `SQL Server` → SQL ; mais `JavaScript` ≠ Java et `NoSQL` ≠ SQL.

```
coverage = compétences couvertes / compétences demandées
score    = Σ (mon niveau / 5) des compétences couvertes / (compétences demandées + 1)
```
- **pondéré par mon niveau** : couvrir une compétence maîtrisée vaut plus ;
- **« + 1 » = prudence** : une offre où l'IA n'a trouvé qu'une compétence ne passe pas devant une offre
  bien décrite où je couvre 6 compétences sur 7.

### Monitoring (CM4) — `track_outcomes.py`, journalisé dans `docs/data/monitoring_log.json`
| Vérification | Seuil | Ce qu'elle détecte |
|---|---|---|
| Candidature sans réponse | > 10 jours | il faut relancer |
| Fraîcheur de la collecte | > 8 jours | le workflow hebdomadaire est en panne |
| Nouvelles offres bien classées | aucune avec score ≥ 0,4 | la recherche s'essouffle |
| Qualité de l'extraction | > 20 % d'offres sans compétence | la source ou l'IA se dégrade |

### Vie privée (CM6)
- Clé API dans les Secrets GitHub, jamais dans le code.
- Publié : uniquement les offres publiables et des **indicateurs agrégés** (aucun nom d'entreprise de mes candidatures).
- Local : offres scrapées, suivi détaillé des candidatures, brouillons de lettres.

---

## Dashboard — 3 catégories de KPI

| Catégorie | Contenu | Décision soutenue |
|---|---|---|
| **Efficacité de la recherche** | tableau des offres classées (filtrable), répartition des scores, compétences manquantes, points forts demandés | où postuler, quoi apprendre, quoi mettre en avant |
| **Résultats** | statuts, **taux de réponse par tranche de score**, rythme hebdomadaire, délai médian | qui relancer ; mon KPI prédit-il les réponses ? |
| **Santé du pipeline** | offres par source, qualité de l'extraction, doublons, journal du monitoring | quelle source garder ; faut-il revoir l'IA ? |

Chaque graphique indique sous son titre la décision qu'il soutient et pourquoi cette forme a été choisie.

---

## Limites connues
- **Jooble ne fournit qu'un extrait** de la description (souvent < 300 caractères) : l'IA trouve peu de
  compétences par offre, et la couverture peut être surestimée.
- La gratification est rarement indiquée : présentée en chiffre, pas en graphique.
- Le scraping (jobspy) est fragile : certains sites bloquent ou ne renvoient rien.
- Le score dépend de toute la chaîne : extraction → correspondance → rédaction.

## Erreurs d'IA détectées (critique de la sortie)
1. **Extraction** : mots génériques renvoyés comme compétences (`"outils"`, `"script de vérification"`),
   et `"API"` manqué alors qu'il figurait dans le titre → consigne renforcée, titre transmis, filtre ajouté.
2. **Rédaction** : « Je suis diplômé en informatique » (faux : étudiant en 5ᵉ année) et qualités non prouvées
   (« autonomie, rigueur ») → statut du candidat et interdictions ajoutés à la consigne.
