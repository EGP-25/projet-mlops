# Déroulé de soutenance — 20 minutes

1. **3 min** — Problème, K = 300, `recall_at_k`, exclusion de la queue après le 10 septembre 2022.
2. **4 min** — `dvc repro` en cache, comparaison MLflow v1 LightGBM / v2 XGBoost, promotion refusée (`promote.py --recall 0`), puis retour arrière réel : `rollback.py 1`, redémarrer l'API, `/health` affiche la version 1, puis `rollback.py 2`.
3. **4 min** — Tableau de bord : file d'alertes, motifs, voisinage, rapport, dossier, décision. Provoquer une erreur en arrêtant l'API.
4. **3 min** — `python scripts/tasks.py drift-demo`, puis rappeler que le réentraînement n'est pas automatique.
5. **2 min** — Trois motifs d'une alerte et `MODEL_CARD.md`.
6. **4 min** — Questions. Chaque membre doit pouvoir expliquer ingest, features causales, métriques, API et base d'audit.
