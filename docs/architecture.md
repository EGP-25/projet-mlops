# Architecture implémentée

Ce document décrit le code réel. En cas d'écart avec `ARCHITECTURE.md`, ce fichier fait foi (D12).

## Chaîne
`ingest` lit le CSV par morceaux, normalise les deux colonnes `Account`, coupe la queue, puis écrit `transactions.parquet`. `circuits` associe les motifs pour l'évaluation seulement. `validate` applique le schéma Pandera. `features` calcule des variables strictement causales. `split` applique le trou `label_delay`. `train` n'utilise pas le test. `evaluate` est la seule étape qui lit `test.parquet`.

## Écarts justifiés
- `graph_mode` vaut `adjacency` avant la fin du banc d'essai, pour limiter le coût des cycles.
- Le budget FLAML local est 120 s au lieu de 600 s.
- Les features numériques sont stockées en `float32`.
- Le remote DVC par défaut est `onedrive`, dossier local synchronisé `C:\Users\fdfdx\OneDrive\aml-dvc-remote`. `artifacts/champion` est versionné par `artifacts/champion.dvc`. Le repli hors remote reste `docs/DATA_CARD.md`.
- Banc sur 250 000 lignes réelles : fenêtres 7,0 s, graphe `adjacency` 0,25 s, `networkx` 0,20 s. Le mode `adjacency` reste configuré. Le calcul complet des features a pris 5,47 min, sous le budget de 45 min.
- Le rejeu `python -m aml.flows.daily_scoring` appelle le scoring directement. Le flux Prefect reste disponible avec `--serve`, car un serveur Prefect local n'est pas requis pour la démonstration.
- Le scoring quotidien calcule SHAP seulement pour les alertes retenues, pas pour les 208 325 lignes du jour de test.
- Le jeu de validation ne couvre que le 8 septembre 2022, et le test que le 10 septembre 2022, à cause du trou de 24 h.
- Le seuil calibré sur la validation vaut environ 0,9999999999994671 : les scores LightGBM sont très concentrés. La règle quotidienne garde le seuil puis le plafond K = 300.
- Latence mesurée le 2026-12-24 à 09:34 UTC sur ce poste avec le protocole complet (`latency_check.py`, 500 appels séquentiels puis 20 fils × 50), API uvicorn à 4 workers : p50 235 ms, p95 444 ms, p99 2259 ms, aucune erreur, débit 24 appels/s. Un appel séquentiel HTTP reste sous 100 ms au p95 (mesure courte du même jour : p95 92 ms). Un score dans le processus coûte environ 48 ms, dont environ 10 ms de prétraitement, 5 ms de prédiction et 21 ms de SHAP. La cible locale de 100 ms n'est pas tenue sur le protocole complet : 20 clients concurrents dépassent les 4 workers, et la RAM libre du poste ne permet pas d'aligner un worker par client. `reports/latency.json` porte cette mesure. Le smoke Docker du même jour, avec le seuil CI de 500 ms, a donné p95 311 ms.
- Le 2026-12-24, les images `aml-api:local` et `aml-ui:local` ont été construites, `docker-smoke` et `docker compose` ont répondu, puis un cluster kind a servi deux réplicas et `rollout undo`. Avast intercepte TLS : le build installe les wheels Linux déjà téléchargés et `libgomp1`, et `kubectl` a dû ignorer la vérification du certificat local du cluster. En CI, sans ces wheels, l'image installe PyPI et `libgomp1` Debian.
- Le pipeline DVC signale `train` modifié parce que `src/aml/models/preprocess.py` a changé pour le service. Le test réel n'a pas été relu : `reports/metrics.json` reste la mesure unique déjà écrite.
- Le registre MLflow contient 21 runs et une seule version enregistrée, le champion 1. `promote.py --recall 0` refuse bien un candidat trop faible. `rollback.py 1` a repositionné l'alias champion sur la seule version existante. Un retour arrière vers une version antérieure distincte ne peut pas être démontré tant qu'une deuxième version n'existe pas.
- Le dépôt distant est `https://github.com/EGP-25/projet-mlops`. La première CI a échoué parce que `.gitignore` contenait `models/`, ce qui excluait aussi `src/aml/models`. La règle est devenue `/models/` pour garder `src/aml/models` dans Git. `.dockerignore` ancre de la même façon `/models/` et `/data/`, pour que `COPY src/` conserve `src/aml/models` et `src/aml/data`. La commande CI `pytest -q` n'ajoute pas la racine du dépôt à `sys.path` : `pythonpath` de pytest inclut donc `.` afin que `tests.conftest` soit importable.
- La grille `run_experiments.py` a produit 20 runs. Le meilleur rappel de validation est un XGBoost ; il n'a pas remplacé le champion, car le test avait déjà été lu pour LightGBM.
- L'environnement local utilise Python 3.11 déjà présent sur le poste. Les versions sont figées dans `requirements*.txt`.
- L'interface analyste demandée est une console React, TypeScript et Vite dans `web/`, et non Streamlit. Le navigateur n'ouvre pas SQLite : les routes `/v1/console` lisent la base via `AlertRepository`. En développement, Vite relaie `/api` vers FastAPI et injecte la première clé de `AML_API_KEYS` sans l'exposer au client. Le re-score d'une alerte lit `data/processed/test.parquet`.
- Le tableau de bord reprend une organisation de console financière : rail latéral, cartes, graphique et thème clair ou sombre. Les textes, mesures et décisions restent ceux du projet AML. Le code source d'un modèle commercial tiers n'est pas repris.
- `src/aml/ui/dashboard.py` reste l'ancien tableau Streamlit ; `python scripts/tasks.py ui` lance la console React.

## Simulation
Les features du test sont précalculées. Le flux quotidien relit `test.parquet` jour par jour et écrit SQLite. La console React interroge uniquement l'API FastAPI. L'API lit SQLite, les rapports et le jeu de test pour le détail d'alerte, la surveillance et le re-score.
