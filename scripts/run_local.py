"""
Lance toute la partie LOCALE du pipeline, dans l'ordre, depuis la racine du dépôt :
    git pull                      (récupère les offres téléchargées par GitHub Actions)
    python scripts/run_local.py
Étapes : fusion des sources -> extraction IA -> score -> brouillons de lettres.
Ensuite : git add docs/data/matches.json && git commit -m "Update matches" && git push
"""
import subprocess, sys

STEPS = ["merge_offer_sources.py", "extract_offers.py", "match_offers.py", "draft_cv.py"]

for step in STEPS:
    print(f"\n===== {step} =====")
    if subprocess.run([sys.executable, f"scripts/{step}"]).returncode != 0:
        sys.exit(f"Arrêt : {step} a échoué (voir le message ci-dessus).")
print("\nTerminé. Publie le résultat : git add docs/data/matches.json && git commit -m \"Update matches\" && git push")
