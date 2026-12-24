# AML Intelligence : spécification technique complète

> Fichier destiné à Cursor AI. À placer à la racine du dépôt sous le nom `ARCHITECTURE.md`
> (et copier en `AGENTS.md` ou dans `.cursor/rules/` pour qu'il soit lu à chaque session).
> Projet de fin de module MLOps, sujet n°20 : « Détection de circuits de blanchiment sur des virements ».
>
> **Version 2** : intègre la revue de cohérence. Les points tranchés sont dans le **registre de décisions D1 à D12** (section 0 bis) ; en cas de contradiction avec un autre passage du fichier, **le registre l'emporte**.

---

## 0. Règles de travail pour Cursor (à lire avant tout)

1. **Ne rien inventer.** Les noms de colonnes du jeu de données viennent du rapport `audit_report.md`
   (produit par `scripts/audit_dataset.py`) et sont fixés dans `config/columns.yaml`. Si une information manque, **demande** au lieu de deviner.
2. **Ne pas figer de versions de mémoire.** Après la première installation réussie, génère `requirements.txt`
   avec des versions exactes (`pip freeze` filtré ou `pip-compile`). Pour chaque bibliothèque dont l'API a changé
   entre versions majeures, **lis la documentation de la version installée** avant d'écrire le code :
   MLflow (`log_model`, alias), Evidently (imports `Report`/presets), Pandera (`import pandera` ou `pandera.pandas`),
   Prefect (v3), SHAP (forme de la sortie binaire), NetworkX (`simple_cycles(length_bound=...)`), FLAML.
3. **Une seule pile technique.** Utilise uniquement les outils de la section 2. N'ajoute aucune dépendance sans le signaler.
4. **Avancer par phases** (section 20). À la fin de chaque phase : tests verts, `dvc repro` fonctionnel,
   mise à jour du README, commit. Puis **arrête-toi et résume** ce qui a été fait avant la phase suivante.
5. **Petits commits** au format `type(scope): message` (`feat`, `fix`, `test`, `docs`, `chore`, `ci`). Jamais un seul gros commit.
6. **Code** : Python 3.11, annotations de types, docstrings et commentaires en **français**, identifiants en **anglais**.
   Formatage et lint avec `ruff`. Pas de code mort. Pas de `print` dans `src/aml` (utiliser `logging`) ; les scripts de `scripts/`
   (dont `audit_dataset.py`, à copier tel quel) peuvent afficher dans la console.
7. **Tout paramètre** (seuils, fenêtres, graines, chemins) vient de `params.yaml` ou `config/*.yaml`. Aucune « valeur magique » dans le code.
8. **Reproductibilité** : graine aléatoire unique `model.seed`, tri déterministe des données, aucun appel réseau pendant `dvc repro`.
9. **Aucune donnée réelle ni secret dans Git.** Les données sont suivies par DVC, les secrets passent par des variables d'environnement.
10. **Chaque fonctionnalité a un test.** Les tests utilisent des données synthétiques minuscules générées par des fixtures, jamais le vrai jeu.
11. **Poste Windows.** Toutes les commandes doivent fonctionner sous Windows (PowerShell) comme sous Linux : chemins avec `pathlib`, aucun script bash,
    aucun `curl`, `make` facultatif (voir D11). Docker Desktop (backend WSL2) est supposé pour Docker et kind.

---

## 0 bis. Registre de décisions (v2) : points tranchés avant J1

| # | Question | Décision |
|---|---|---|
| **D1** | Queue du jeu IBM (jours après la période utile, presque uniquement du blanchiment) | `data.end_date` dans `params.yaml`, appliqué dans `ingest` **avant tout calcul**. L'audit détecte les jours atypiques (taux de positifs > 20 % ou volume < 2 % de la médiane). Si l'audit confirme une queue, `end_date` = dernier jour normal (l'analyse initiale indique le **10 septembre 2022**, **à confirmer par l'audit**). Les lignes exclues vont dans `data/interim/excluded_tail.parquet`, leur nombre est consigné dans `docs/DATA_CARD.md`, et **toutes les métriques sont calculées sur la période retenue**. Sinon `end_date: null`. |
| **D2** | Circuits ou transactions | Le modèle note des **transactions** (écrit dans `docs/framing.md`). Le fichier de motifs `HI-Small_Patterns.txt` est versionné par DVC, et l'étape `circuits` associe chaque transaction à un circuit. Il sert à l'**évaluation seulement** (jamais de feature ni de label d'entraînement) : circuits coupés entre périodes et `circuit_recall_at_k`. |
| **D3** | Remote DVC | Le remote doit être **accessible hors du PC** (DagsHub, Google Drive, stockage S3 compatible ou dossier partagé). Un dossier local n'est acceptable que pour le développement. Critère : un `git clone` dans un dossier vide, sur une autre machine, suivi de `dvc pull` récupère les données. Repli : `docs/DATA_CARD.md` donne la source, le nom des fichiers et leur empreinte SHA-256 pour retélécharger les données. |
| **D4** | Définition d'alerte | **Une seule règle** : une transaction est une alerte si `risk_score ≥ threshold`, où `threshold` est calibré sur `valid` pour ≈ K alertes par jour et stocké dans `threshold.json`. **API** : `is_alert = score ≥ threshold` (une ligne isolée, pas de plafond). **Flux quotidien** : transactions au-dessus du seuil, triées par score, **plafonnées à K** par jour ; le surplus est compté dans `daily_runs.n_overflow`. **Tableau de bord** : affiche ce qui est dans SQLite. Le « top K par jour » est une **métrique d'évaluation** (classement), pas la règle opérationnelle. |
| **D5** | Référence de la phase 1 | `baseline_v0` : régression logistique sur les seules features de **niveau transaction** (7.1), calculées par `tx_level_features(df)`, avec `temporal_split` (code de la section 8) appliqué à `interim/transactions.parquet`. L'encodage et l'imputation sont ajustés sur le train. Résultat : `reports/baseline_metrics.json`. La régression logistique sur toutes les features (`logreg_full`) vient ensuite, en phase 3. |
| **D6** | Latence | Protocole minimal **sans Locust** : `scripts/latency_check.py` (voir 11.4), exécuté localement, dans `docker-smoke` et en CI. Locust reste un extra. |
| **D7** | Artefacts du champion | `artifacts/champion/` n'est **pas** dans Git. Il est produit par `export_champion.py` puis versionné par **DVC** (`dvc add artifacts/champion`), donc un clone + `dvc pull` suffit pour construire l'image sans MLflow. En CI (sans `dvc pull`), `scripts/make_mini_champion.py` entraîne un mini-modèle sur données synthétiques et écrit la même arborescence. |
| **D8** | Un seul délai de labels | `split.label_delay` (par défaut `"24h"`, durée absolue). Il définit **à la fois** le trou entre périodes du découpage et le délai de calcul de la performance différée dans la surveillance. Les anciens `embargo_frac` et `label_delay_days` sont supprimés. |
| **D9** | Encodage des catégories | `features.parquet` garde les catégories en **chaînes**. L'encodeur est ajusté sur le train dans `models/preprocess.py` (étape `train`), sérialisé avec le modèle et exporté dans `artifacts/champion/preprocessor.joblib`. |
| **D10** | Seuils de validation `null` | Tant que `gate.min_recall_at_k_valid` est `null`, `promote.py` **refuse** (code ≠ 0, message « seuil non fixé au J1 »), sauf `--bootstrap` pour la toute première promotion (consignée). Deux seuils distincts : `..._valid` (promotion, sélection sur valid) et `..._test` (contrôle de CI sur `reports/metrics.json`). Le CI est ignoré tant que `reports/metrics.json` n'existe pas, puis échoue si un seuil est `null`. |
| **D11** | Poste Windows | Point d'entrée unique : `python scripts/tasks.py <tâche>` (argparse + `subprocess`, sans dépendance). Le `Makefile` est un simple relais facultatif. |
| **D12** | Quel document fait foi | `ARCHITECTURE.md` est la **spécification de départ** (gelée, modifiée seulement avec accord de l'équipe). `docs/architecture.md` décrit l'architecture **telle qu'implémentée** et liste les écarts justifiés ; il **fait foi** pour l'état réel du code. |

---

## 1. Objectif et cadrage

**Produit.** Une plateforme qui classe les transactions bancaires selon leur risque de blanchiment, explique chaque alerte
par ses trois motifs principaux, et permet à un analyste de conformité de prendre une décision tracée.
Le modèle **propose**, l'analyste **décide**. Aucune décision automatique n'est prise.

**Contrainte métier.** Une cellule de conformité de trois personnes ne peut traiter qu'un nombre limité d'alertes par jour :
`alerts.budget_per_day` (= K).

**Métriques** (évaluation toujours sur la distribution réelle, jamais sur un jeu rééquilibré) :
- `recall_at_k` : part des transactions positives retrouvées parmi les K meilleures alertes de chaque jour (moyenne pondérée par le nombre de positifs).
- `precision_at_k` : part de vraies alertes parmi les K alertes de chaque jour.
- `pr_auc` (average precision) : métrique principale de comparaison des modèles.
- `roc_auc` : indiquée pour mémoire seulement.

**Critère de succès** (à fixer au jalon J1, **après** la référence simple) : « `recall_at_k` ≥ X % pour K alertes par jour »,
où X = performance de la référence + une amélioration réaliste. À écrire dans `docs/framing.md`.

**Choix de K.** `alerts.budget_per_day` vaut `null` par défaut : le pipeline **échoue** tant que K n'est pas fixé (au J1).
L'audit affiche le nombre moyen de positifs par jour et le **rappel maximal atteignable** `min(1, K / positifs_par_jour)`. Choisir K parmi des valeurs
qui laissent un rappel maximal significatif, le justifier par la capacité de l'équipe (trois analystes) et l'écrire dans `docs/framing.md`.
Toujours reporter `max_recall_at_k` à côté de `recall_at_k`.

**Unité d'alerte.** Le modèle note chaque **transaction**. La règle d'alerte est unique (D4). Le tableau de bord propose aussi une vue par
**compte émetteur** (score maximal et nombre d'alertes sur les derniers jours). Le sujet parle de circuits : l'évaluation par circuit (D2) complète l'évaluation par transaction.

**Données.** Jeu synthétique **IBM AML** (variante `HI-Small` en premier choix, `LI-Small` si besoin) ; plan B : **PaySim**.
La décision GO / NO-GO vient du rapport d'audit. Les labels sont ceux d'un générateur synthétique : le rapport final doit dire ce qui resterait à valider sur de vraies données.

---

## 2. Pile technique figée

| Composant | Outil | Rôle |
|---|---|---|
| Langage | Python 3.11 | |
| Données | pandas, pyarrow (Parquet) | manipulation, stockage colonne |
| Validation | pandera | schémas de données |
| Graphes | networkx | variables de graphe légères |
| ML | scikit-learn, LightGBM (modèle principal), XGBoost (comparaison) | |
| AutoML | FLAML | recherche automatique comparée à la référence |
| Explicabilité | SHAP, Fairlearn | explications locales/globales, écart entre groupes |
| Versioning données | DVC | données, pipeline `dvc.yaml`, métriques |
| Suivi d'expériences | MLflow | runs, registre, alias |
| Orchestration | Prefect (v3) | scoring quotidien, réentraînement |
| API | FastAPI + Pydantic + uvicorn | service d'inférence |
| Interface | Streamlit | tableau de bord analyste |
| Base d'audit | SQLite (module `sqlite3`) | alertes et décisions |
| Tests | pytest, httpx (via `TestClient`) | |
| Qualité | ruff, pre-commit | |
| Charge | locust | mesure de latence |
| Surveillance | Evidently | dérive des données et des performances |
| Conteneurs | Docker, Docker Compose | |
| Orchestration de conteneurs | Kubernetes avec kind | déploiement, mise à jour progressive, retour arrière |
| CI/CD | GitHub Actions | lint, tests, build, contrôle de métriques |

**Niveaux de priorité** (si le planning dérape, couper de bas en haut) :
1. Socle noté : tout ce qui précède, sauf les trois lignes du niveau 3.
2. Fin de projet : Kubernetes.
3. Extras : test de charge Locust, V2 du tableau de bord (graphe), mise en ligne publique.

---

## 3. Architecture globale

```mermaid
flowchart LR
  RAW[data/raw CSV + patterns<br/>suivi DVC] --> ING[ingest]
  ING --> CIR[circuits<br/>évaluation seulement]
  ING --> VAL[validate<br/>pandera]
  VAL --> FEAT[features<br/>pandas + networkx]
  FEAT --> SPL[split temporel<br/>avec trou]
  SPL --> TRN[train<br/>baseline, LightGBM, XGBoost, FLAML]
  TRN --> EVA[evaluate<br/>reports/metrics.json]
  TRN <--> MLF[(MLflow<br/>runs + registre + alias)]
  EVA --> PRO[promote<br/>alias champion si seuil atteint]
  PRO --> EXP[export champion<br/>artifacts/champion]
  EXP --> API[FastAPI<br/>/v1/score]
  EXP --> PRE[Prefect<br/>scoring quotidien]
  PRE --> DB[(SQLite<br/>alerts + decisions)]
  PRE --> MON[Evidently<br/>dérive]
  API -.->|infos modèle, re-score| UI[Streamlit<br/>tableau de bord analyste]
  DB --> UI
  MON --> UI
  MON -->|alerte de dérive| RET[retrain_flow]
  RET --> TRN
```

**Principe de simulation de production.** Le jeu est historique. La « production » est simulée en rejouant le jeu de **test**
jour par jour. Les features sont calculées **de façon causale** (section 7) et précalculées une seule fois ; un test automatique
prouve que le calcul sur des données tronquées donne les mêmes valeurs, ce qui garantit qu'aucune information du futur n'est utilisée.
Le README doit l'expliquer honnêtement.

**Rôles.** Le flux Prefect **écrit** les alertes dans SQLite ; le tableau de bord **lit** SQLite (source d'affichage, y compris hors ligne) et n'appelle l'API que pour afficher les informations du modèle et pour un re-score de démonstration.

---

## 4. Arborescence du dépôt

```
aml-intelligence/
├── .github/workflows/ci.yml
├── .cursor/rules/                 # copie de ce fichier (optionnel)
├── .dvc/  .dvcignore
├── .env.example
├── .gitignore  .dockerignore  .pre-commit-config.yaml
├── ARCHITECTURE.md  README.md  MODEL_CARD.md  pyproject.toml  Makefile (relais facultatif)
├── dvc.yaml  dvc.lock  params.yaml
├── MLproject                       # optionnel : point d'entrée MLflow Projects
├── requirements.txt  requirements-dev.txt  requirements-api.txt  requirements-ui.txt
├── config/
│   ├── columns.yaml                # mapping des colonnes du jeu choisi
│   ├── reason_templates.yaml       # feature -> phrase française
│   └── logging.yaml
├── data/
│   ├── raw/                        # CSV et fichier de motifs d'origine (DVC)
│   ├── interim/                    # transactions nettoyées (DVC)
│   ├── processed/                  # features, train/valid/test (DVC)
│   └── app/                        # base SQLite (hors Git)
├── docs/
│   ├── DATA_CARD.md  framing.md  retraining_policy.md  compliance.md
│   ├── architecture.md (état réel, fait foi, D12)  demo_script.md  ai_usage.md  decisions.md
│   └── audit_report.md
├── k8s/                            # manifests Kubernetes (section 15)
├── scripts/
│   ├── audit_dataset.py            # fourni, à copier tel quel
│   ├── run_experiments.py          # lance >= 15 runs MLflow
│   ├── promote.py  rollback.py  export_champion.py
│   ├── simulate_drift.py  check_metrics.py  init_db.py  make_model_card.py
│   ├── tasks.py                    # point d'entrée unique multiplateforme (D11)
│   ├── latency_check.py  bench_features.py  make_mini_champion.py
│   └── load_test.py                # locustfile (extra)
├── src/aml/
│   ├── __init__.py  config.py  logging_setup.py  paths.py
│   ├── data/      ingest.py  circuits.py  schemas.py  validate.py  split.py
│   ├── features/  builder.py  windows.py  graph.py  names.py
│   ├── models/    baseline.py  preprocess.py  train.py  automl.py  evaluate.py  metrics.py
│   │              registry.py  lineage.py
│   ├── explain/   shap_explainer.py  reasons.py  fairness.py
│   ├── serving/   app.py  schemas.py  security.py  model_store.py  settings.py
│   ├── alerts/    db.py  repository.py  service.py
│   ├── monitoring/drift.py  performance.py  policy.py
│   ├── flows/     daily_scoring.py  retrain.py
│   └── ui/        dashboard.py  pages/ ...
├── tests/
│   ├── conftest.py                 # fixtures de données synthétiques
│   ├── unit/  api/  integration/
├── Dockerfile.api  Dockerfile.ui  docker-compose.yml
├── artifacts/champion/             # généré par export_champion.py, versionné par DVC (D7)
├── reports/                        # *.json de métriques dans Git ; le reste ignoré
├── models/  mlflow/                # sorties locales (ignorées par Git)
└── tests/fixtures/                 # données synthétiques
```

---

## 5. Configuration

### 5.1 `params.yaml` (valeurs par défaut, à ajuster après l'audit)

```yaml
data:
  columns_config: config/columns.yaml      # config/columns_paysim.yaml pour le plan B
  raw_path: data/raw/HI-Small_Trans.csv
  patterns_path: data/raw/HI-Small_Patterns.txt   # null si absent (PaySim)
  end_date: null               # D1 : dernier jour retenu (ex. "2022-09-10" si l'audit confirme une queue)
  sample_rows: null            # N premières lignes APRÈS tri chronologique (mode développement)

split:
  train_frac: 0.6
  valid_frac: 0.2
  label_delay: "24h"           # D8 : trou entre périodes ET délai de performance différée
  min_positives_per_split: 100 # le découpage échoue sous ce nombre de positifs (valid et test)

features:
  windows: ["6h", "24h", "72h"]   # horodatage à la minute : la fenêtre 1h serait souvent vide (voir 7.1)
  graph_window: "72h"
  graph_snapshot_freq: "1D"
  cycle_max_len: 3
  graph_mode: networkx         # networkx | adjacency (décidé par bench_features.py, voir 7.4)
  max_minutes: 45              # budget de temps pour l'étape features

model:
  seed: 42
  weighting: none              # none | auto (auto : scale_pos_weight = n_négatifs / n_positifs du train)
  main: lightgbm
  lightgbm: {n_estimators: 400, learning_rate: 0.05, num_leaves: 63, min_child_samples: 50, subsample: 0.8, colsample_bytree: 0.8}
  xgboost:  {n_estimators: 400, learning_rate: 0.05, max_depth: 6, subsample: 0.8, colsample_bytree: 0.8}
  logreg:   {C: 1.0, max_iter: 1000, class_weight: balanced}

automl:
  time_budget_s: 600
  metric: ap
  estimator_list: ["lgbm", "xgboost"]

alerts:
  budget_per_day: null         # K : à fixer au J1 (le pipeline échoue tant que c'est null)

gate:
  min_recall_at_k_valid: null  # D10 : seuil de promotion (valid), à fixer au J1
  min_recall_at_k_test: null   # D10 : contrôle de CI sur reports/metrics.json
  min_gain_vs_champion: 0.0

monitoring:
  drift_share_threshold: 0.3
  consecutive_days: 3
  recall_drop_rel: 0.2
  reference_sample: 100000

fairness:
  big_bank_quantile: 0.9       # « grande banque » : top 10 % des banques émettrices par nombre de transactions (calculé sur le train)
  top_currencies: 5            # devises distinctes conservées, les autres regroupées en « autres »

serving:
  latency_p95_ms_target: 100
  latency_p95_ms_ci: 500       # seuil indulgent pour une machine de CI
  model_dir: artifacts/champion

mlflow:
  tracking_uri: sqlite:///mlflow/mlflow.db
  artifact_root: ./mlflow/artifacts
  experiment: aml-risk
  registered_model: aml-risk-model
```

### 5.2 `config/columns.yaml` (exemple IBM AML ; **à vérifier avec l'audit**)

```yaml
dataset: ibm_aml
raw_columns_in_order: [Timestamp, "From Bank", Account, "To Bank", Account, "Amount Received", "Receiving Currency", "Amount Paid", "Payment Currency", "Payment Format", "Is Laundering"]
rename:                         # noms normalisés utilisés partout dans le code
  timestamp: ts
  from_bank: src_bank
  account_from: src_account
  to_bank: dst_bank
  account_to: dst_account
  amount_received: amount_received
  receiving_currency: currency_received
  amount_paid: amount_paid
  payment_currency: currency_paid
  payment_format: payment_format
  is_laundering: label
timestamp_format: "%Y/%m/%d %H:%M"
time_kind: datetime              # ou step_hours (PaySim)
```

Le fichier IBM contient deux colonnes `Account` : la première est l'émetteur, la seconde le destinataire (même logique que dans `audit_dataset.py`).
Si le plan B (PaySim) est retenu, on utilise `config/columns_paysim.yaml` avec `time_kind: step_hours` : `ingest` convertit l'entier `step` en horodatage synthétique
(`2022-01-01 00:00 + step heures`), ce qui rend les fenêtres horaires applicables. Le reste du code **ne change pas** : tout le code en aval utilise les noms normalisés de la colonne de droite.

### 5.3 `.env.example`

```
AML_API_KEYS=change-me-key-1,change-me-key-2
AML_DB_PATH=data/app/aml.db
AML_MODEL_DIR=artifacts/champion
AML_API_URL=http://localhost:8000
MLFLOW_TRACKING_URI=sqlite:///mlflow/mlflow.db
```

---

## 6. Pipeline de données (DVC)

### 6.1 Initialisation

```
git init
dvc init
dvc remote add -d storage <URL_DU_REMOTE>      # D3 : accessible hors de ce PC (DagsHub, Drive, S3 compatible, dossier partagé)
dvc add data/raw/HI-Small_Trans.csv
dvc add data/raw/HI-Small_Patterns.txt
git add data/raw/*.dvc data/raw/.gitignore .dvc
dvc push
```
**Critère de réussite :** dans un dossier vide d'une autre machine, `git clone` puis `dvc pull` récupère les deux fichiers.

### 6.2 `dvc.yaml`

```yaml
stages:
  ingest:
    cmd: python -m aml.data.ingest
    deps: [src/aml/data/ingest.py, data/raw/HI-Small_Trans.csv, config/columns.yaml]
    params: [data]
    outs:
      - data/interim/transactions.parquet
      - data/interim/excluded_tail.parquet

  circuits:                       # évaluation seulement (D2). Avec PaySim : supprimer cette étape et ses dépendances dans `split` et `evaluate`
    cmd: python -m aml.data.circuits
    deps: [src/aml/data/circuits.py, data/raw/HI-Small_Patterns.txt, data/interim/transactions.parquet]
    outs: [data/interim/circuits.parquet]

  validate:
    cmd: python -m aml.data.validate
    deps: [src/aml/data/validate.py, src/aml/data/schemas.py, data/interim/transactions.parquet]
    outs: [reports/validation_report.json]

  baseline:                       # D5 : référence du J1, features de niveau transaction seulement
    cmd: python -m aml.models.baseline
    deps: [src/aml/models/baseline.py, src/aml/features/names.py, src/aml/data/split.py, data/interim/transactions.parquet]
    params: [split, alerts, model.logreg]
    metrics:
      - reports/baseline_metrics.json:
          cache: false

  features:
    cmd: python -m aml.features.builder
    deps: [src/aml/features, data/interim/transactions.parquet, reports/validation_report.json]
    params: [features]
    outs: [data/processed/features.parquet]
    metrics:
      - reports/features_coverage.json:
          cache: false

  split:
    cmd: python -m aml.data.split
    deps: [src/aml/data/split.py, data/processed/features.parquet, data/interim/circuits.parquet]
    params: [split]
    outs:
      - data/processed/train.parquet
      - data/processed/valid.parquet
      - data/processed/test.parquet
      - reports/split_summary.json:
          cache: false

  train:                          # n'utilise JAMAIS test.parquet
    cmd: python -m aml.models.train
    deps: [src/aml/models, data/processed/train.parquet, data/processed/valid.parquet]
    params: [model, automl, alerts]
    outs: [models/candidate]

  evaluate:                       # seule étape qui lit le test
    cmd: python -m aml.models.evaluate
    deps: [src/aml/models/evaluate.py, src/aml/models/metrics.py, models/candidate, data/processed/test.parquet, data/interim/circuits.parquet]
    params: [alerts]
    metrics:
      - reports/metrics.json:
          cache: false
    plots:
      - reports/pr_curve.csv:
          cache: false
```

`reports/metrics.json`, `reports/baseline_metrics.json`, `reports/features_coverage.json` et `reports/split_summary.json` restent dans **Git** (`cache: false`) : ils sont petits, et la CI les contrôle sans télécharger les données.
Les étapes sont écrites pour être **rejouables** : `dvc repro` à partir d'un clone propre doit reconstruire tout (après `dvc pull`), et `dvc status` doit afficher « up to date ».
La démonstration du cache : modifier un paramètre de `model` ne relance que `train` et `evaluate`.

### 6.3 Détail des étapes

**`ingest`** : lit le CSV par morceaux, renomme les colonnes selon `columns.yaml` (en gérant les deux `Account`), convertit `ts` en `datetime64`,
`label` en `int8`, les montants en `float64`, les identifiants en `string`. Ajoute `tx_id` (entier croissant après tri stable par `ts`, puis ordre d'origine).
Applique `data.end_date` (D1) : les lignes postérieures partent dans `excluded_tail.parquet`. Si `time_kind` vaut `step_hours`, convertit `step` en horodatage synthétique.
Écrit un Parquet **trié par `ts`**. Si `data.sample_rows` n'est pas nul, ne garde que les N **premières lignes après le tri chronologique** (un préfixe temporel, donc un découpage cohérent).

**`validate`** (Pandera, `src/aml/data/schemas.py`) : schéma strict, avec :
- types attendus ; `ts` non nul ; `label` dans {0, 1} ; montants ≥ 0 ; identifiants de comptes non vides ;
- unicité de `tx_id` ; ordre croissant de `ts` après tri ;
- contrôle de la distribution : taux de positifs entre 0 et 5 %.
Écrit `reports/validation_report.json` (nombre de lignes, violations, taux de positifs). **Échoue** (code de sortie ≠ 0) si une règle bloquante est violée.

**`split`** : voir section 8.

---

## 7. Features (strictement causales)

**Règle absolue :** la valeur d'une feature pour une transaction à l'instant `t` n'utilise que des transactions d'instant **strictement antérieur** à `t`
(fenêtres `closed="left"`). La colonne `label` n'est jamais utilisée pour calculer une feature (pas d'historique de labels).

### 7.1 Liste des features (`src/aml/features/names.py` en est la source unique)

**Niveau transaction**
- `log_amount_paid`, `amount_ratio` (= `amount_paid / amount_received`, 1.0 si division par zéro)
- `is_cross_currency` (devise payée ≠ devise reçue), `is_same_bank`, `is_self_transfer` (compte émetteur = compte destinataire)
- `hour`, `dayofweek`
- `payment_format`, `currency_paid` : laissés en **chaînes** dans `features.parquet` (D9) ; l'encodage est appris sur le train dans `models/preprocess.py`, valeur inconnue → `NaN`

**Fenêtres par compte** (pour chaque fenêtre `w` de `features.windows`)
Construire une table d'événements par compte : chaque transaction produit un événement « sortie » pour l'émetteur et un événement « entrée » pour le destinataire (colonnes : `account`, `ts`, `direction`, `amount`).
Calculer par compte, avec `closed="left"` : nombre et somme des sorties, nombre et somme des entrées. Puis rattacher à chaque transaction les valeurs de son émetteur (préfixe `src_`) et de son destinataire (préfixe `dst_`) :
- `src_n_out_{w}`, `src_sum_out_{w}`, `src_n_in_{w}`, `src_sum_in_{w}`
- `dst_n_out_{w}`, `dst_sum_out_{w}`, `dst_n_in_{w}`, `dst_sum_in_{w}`
- `src_pass_through_{w}` = `min(sum_in, sum_out) / max(sum_in, sum_out, eps)` (argent qui entre puis ressort vite)
- `src_secs_since_last_in` : secondes depuis la dernière entrée du compte émetteur (`NaN` si aucune)

Implémentation : trier par (`account`, `ts`), indexer par `ts`, puis `groupby("account")[col].rolling(w, closed="left")`.
Vérifier la performance sur 1 jour de données avant de lancer sur tout ; sinon, passer à des agrégats par blocs horaires. Les ex æquo sur `ts` : appliquer la règle « strictement antérieur », donc deux transactions simultanées ne se voient pas.
Les horodatages IBM sont **à la minute** : les ex æquo sont fréquents et les fenêtres courtes sont souvent vides. D'où la fenêtre minimale de 6 h par défaut ;
l'étape `features` écrit `reports/features_coverage.json` (part des lignes dont chaque feature de fenêtre est non nulle) pour décider des fenêtres à garder.

**Graphe léger** (NetworkX, `src/aml/features/graph.py`)
Un instantané par jour `D` (fréquence `graph_snapshot_freq`) : graphe orienté pondéré des transactions de `[D - graph_window, D[` (**jusqu'au début du jour D, exclu**, donc conservateur et sans fuite intra-journalière).
Attacher aux transactions du jour `D` :
- `{src|dst}_g_out_deg`, `{src|dst}_g_in_deg` (nombre de contreparties distinctes)
- `{src|dst}_g_out_flow`, `{src|dst}_g_in_flow` (montants cumulés)
- `{src|dst}_g_in_cycle` (1 si le compte appartient à un cycle orienté de longueur ≤ `cycle_max_len` dans l'instantané), `{src|dst}_g_n_cycles`
- `pair_seen_before` (1 si le couple émetteur → destinataire existe déjà dans l'instantané)

Pour les cycles, deux implémentations derrière `features.graph_mode` : `networkx` (`nx.simple_cycles(G, length_bound=cycle_max_len)`) et `adjacency` (cycles de longueur 2 par intersection d'ensembles, de longueur 3 par intersection de voisinages).
**Choix mesuré** par `scripts/bench_features.py` (voir 7.4), pas décidé à l'avance.

### 7.4 Budget de calcul et critère de bascule
Ordre de grandeur de HI-Small : ~5,1 millions de lignes, ~515 000 comptes. L'étape `features` doit tenir en **`features.max_minutes` minutes** (défaut 45) et en mémoire raisonnable (16 Go).
`scripts/bench_features.py` mesure, sur **un jour** de données, le temps des fenêtres par compte et celui de chaque `graph_mode`, puis extrapole à la durée totale.
- Si l'extrapolation dépasse `max_minutes` pour les fenêtres : passer à des agrégats par **blocs horaires** (au lieu de `rolling` par compte), en conservant la règle de causalité.
- Si `networkx` dépasse le budget : utiliser `adjacency` ; si cela dépasse encore, limiter les cycles de longueur 3 aux comptes de degré ≥ 2 et le consigner.
- Réduire l'empreinte mémoire : `float32`, colonnes `category` pour les identifiants de banque, lecture Parquet par colonnes.
Consigner le choix et les mesures dans `docs/architecture.md`.

### 7.2 Sortie
`data/processed/features.parquet` : colonnes `tx_id`, `ts`, `src_account`, `dst_account`, `label`, plus toutes les features.
Le fichier `schemas.py` définit aussi le schéma Pandera de ce fichier (aucune valeur infinie, features numériques ou catégorielles attendues).

### 7.3 Tests obligatoires (`tests/unit/test_features_causal.py`)
1. **Causalité** : sur un jeu synthétique, calculer les features sur l'ensemble puis sur le sous-ensemble `ts ≤ T` ; les lignes communes ont des features **identiques**.
2. **Insensibilité au futur** : modifier arbitrairement les montants des transactions postérieures à `T` ne change aucune feature des transactions antérieures à `T`.
3. **Insensibilité au label** : permuter la colonne `label` ne change aucune feature.
4. **Ex æquo** : deux transactions de même `ts` sur le même compte ne se comptent pas mutuellement.
5. Cas limites : montant reçu nul, compte sans historique, auto-transfert.

---

## 8. Découpage temporel (`src/aml/data/split.py`)

Fonction : `temporal_split(df, train_frac, valid_frac, label_delay) -> (train, valid, test)`.
Avec `span = ts.max() - ts.min()`, `c1 = tmin + span * train_frac`, `c2 = tmin + span * (train_frac + valid_frac)`, `e = label_delay` (durée absolue, D8) :
- train : `ts < c1`
- valid : `c1 + e ≤ ts < c2`
- test : `ts ≥ c2 + e`

Aucune transaction n'appartient à deux périodes. Écrire `reports/split_summary.json` (dates de coupure, lignes et positifs par période).
**Échouer** si valid ou test contient moins de `min_positives_per_split` positifs (valeur lue dans `params.yaml`, ajoutée à la section `split`, défaut 100).
Tout ajustement (encodage des catégories, normalisation) se fait **sur le train uniquement**.
Avec `circuits.parquet` (D2), écrire dans `reports/split_summary.json` le nombre de circuits dont les transactions tombent dans **plusieurs périodes** (risque de fuite, à discuter dans le rapport).
Le découpage s'applique **après** l'exclusion de la queue (D1), sur la période retenue.

Tests : pas de chevauchement, ordre des périodes, échec si trop peu de positifs, trou respecté.

---

## 9. Modélisation, évaluation et MLflow

### 9.1 Modèles
- **Références simples** : `baseline_v0` (D5, features de niveau transaction, étape `baseline` du J1) puis `logreg_full` (toutes les features), toutes deux régression logistique avec `StandardScaler` et imputation par la médiane, ajustés sur le train.
- **Prétraitement** (`models/preprocess.py`, D9) : encodeur des catégories et imputation, ajustés dans `train` sur le train uniquement, sérialisés avec le modèle.
- **Modèle principal** : LightGBM (`model.main`). **Comparaison** : XGBoost. Catégories : natif LightGBM ; pour XGBoost, utiliser `enable_categorical` ou un encodage ordinal appris sur le train.
- **AutoML** (`automl.py`) : FLAML `AutoML.fit(..., task="classification", metric="ap", estimator_list=..., time_budget=..., eval_method="holdout", X_val=..., y_val=...)` avec le jeu **valid** chronologique (pas de validation croisée aléatoire).
- Déséquilibre : tester `model.weighting: none` et `auto` (`scale_pos_weight = n_négatifs / n_positifs` du train) ; **l'évaluation reste sur la distribution réelle**.

### 9.2 Métriques (`src/aml/models/metrics.py`)
Fonctions pures et testées. « Jour » = date calendaire de `ts`. Définitions exactes :
- **Classement par jour** : tri par `risk_score` décroissant puis `tx_id` croissant (départage déterministe des égalités). Nombre d'alertes du jour : `alerts_day = min(K, n_day)`.
- `recall_at_k` (micro) = Σ_jours `TP_day` / Σ_jours `P_day`, avec `TP_day` = positifs parmi les `alerts_day` premiers et `P_day` = positifs du jour. Un jour sans positif contribue 0 aux deux sommes. Si Σ `P_day` = 0 : erreur explicite.
- `daily_recall_mean` : moyenne de `TP_day / P_day` sur les jours avec `P_day ≥ 1` (indicatif).
- `precision_at_k` = Σ `TP_day` / Σ `alerts_day` (un jour de moins de K transactions compte `n_day`).
- `max_recall_at_k` = Σ `min(K, P_day)` / Σ `P_day` : plafond atteignable, **toujours reporté à côté**.
- `pr_auc` (`average_precision_score`) ; `roc_auc` pour mémoire.
- `circuit_recall_at_k` (si `circuits.parquet` existe) : part des circuits dont **au moins une** transaction est dans le top K de son jour.
- `choose_threshold_for_budget(valid_scores, valid_ts, k)` : plus petit seuil tel que le nombre moyen quotidien de transactions `≥ seuil` sur valid soit ≤ K ; renvoie le seuil et la moyenne obtenue.
Tests : valeurs calculables à la main, K supérieur au nombre de lignes du jour, jour sans positif, scores tous égaux, circuit réparti sur deux jours.

### 9.3 Suivi MLflow (`train.py`, `registry.py`, `lineage.py`)
- Backend : `sqlite:///mlflow/mlflow.db` (nécessaire pour le registre), artefacts dans `mlflow/artifacts`. Lancer `mlflow server` en local (`python scripts/tasks.py mlflow`).
- Chaque run enregistre : paramètres du modèle, métriques sur **valid** (préfixe `valid_`) ; les métriques **test** (préfixe `test_`) ne sont écrites que par `evaluate.py`, qui les ajoute au run du candidat (`models/candidate/run_id.txt`) : on choisit sur valid et on rapporte sur test une seule fois, temps d'entraînement, taille du modèle, signature (`infer_signature`), exemple d'entrée, importance des features.
- **Lien DVC ↔ MLflow (`lineage.py`)** : chaque run reçoit les tags `git_commit` (`git rev-parse HEAD`), `git_dirty` (booléen), `dvc_train_md5` et `dvc_test_md5` (lus dans `dvc.lock`), `params_hash` (hash de `params.yaml`). Enregistrer aussi le jeu avec `mlflow.log_input`. Objectif démontrable : à partir d'une version du registre, retrouver le commit et les données exactes.
- **`scripts/run_experiments.py`** : lance **au moins 15 runs comparables** : régression logistique (3 valeurs de `C`), LightGBM (au moins 6 combinaisons `num_leaves`/`learning_rate`/`n_estimators`), XGBoost (au moins 4 combinaisons), FLAML (1 à 2 runs), avec ou sans pondération. Les runs partagent la même expérience et les mêmes métriques.
- **Registre** : modèle `aml-risk-model`. Utiliser les **alias** (`champion`, `challenger`), pas les anciens « stages ».
- **`scripts/promote.py`** : compare la version candidate au `champion` actuel sur le jeu **valid** ; promeut (`set_registered_model_alias`) seulement si `recall_at_k ≥ gate.min_recall_at_k_valid` **et** gain ≥ `gate.min_gain_vs_champion`.
  Sinon, sortie avec code ≠ 0 et message clair (« modèle refusé »). Si `min_recall_at_k_valid` vaut `null`, le script refuse (D10), sauf avec `--bootstrap` pour la première promotion.
  C'est la validation automatique qui refuse un mauvais modèle.
- **`scripts/rollback.py <version>`** : repositionne l'alias `champion` sur la version indiquée. Doit être démontrable en 30 secondes.
- Le seuil d'alerte (section 9.2) et la liste ordonnée des features sont enregistrés comme artefacts du modèle (`threshold.json`, `feature_schema.json`).

### 9.4 Évaluation (`evaluate.py`)
Évalue le modèle candidat sur **test** (seule étape qui le lit) et écrit `reports/metrics.json` (`pr_auc`, `roc_auc`, `recall_at_k`, `max_recall_at_k`, `precision_at_k`, `circuit_recall_at_k`, K, seuil, version des données, période retenue) et `reports/pr_curve.csv`.
Compare toujours aux deux références et l'écrit dans le JSON (`baseline_v0_recall_at_k`, `logreg_full_recall_at_k`, `gain_vs_baseline_v0`).

---

## 10. Explicabilité, équité, fiche modèle

### 10.1 Explications (`src/aml/explain/`)
- `shap_explainer.py` : `shap.TreeExplainer` sur le modèle principal. **Gérer les deux formes de sortie** de `shap_values` pour la classification binaire (liste de deux tableaux ou tableau unique) : écrire une fonction qui renvoie toujours la contribution vers la classe positive.
- **Global** : graphique d'importance SHAP sur un échantillon du test, sauvegardé dans `reports/shap_global.png` et artefact MLflow.
- **Local** : `top_reasons(row, k=3)` renvoie les 3 features qui augmentent le plus le risque (contribution SHAP positive), sous la forme `[{"feature","value","shap","text"}]`.
- `reasons.py` : convertit chaque feature en phrase française via `config/reason_templates.yaml`, par exemple :
```yaml
src_n_out_24h: "Nombre élevé de virements émis par ce compte en 24 h ({value:.0f})"
src_pass_through_24h: "L'argent reçu ressort presque aussitôt (taux de passage {value:.2f})"
src_g_in_cycle: "Le compte émetteur appartient à une boucle de virements récente"
```
Chaque feature de `names.py` doit avoir un modèle de phrase ; un test échoue sinon. Les phrases sont **neutres** : on signale un comportement à vérifier, jamais une culpabilité.

### 10.2 Équité et écart entre groupes (`fairness.py`)
Le jeu ne contient pas d'attribut personnel : analyser l'écart entre **groupes opérationnels** définis ainsi : (1) `payment_format` (toutes les modalités) ; (2) `currency_paid` (les `fairness.top_currencies` plus fréquentes, le reste regroupé en « autres ») ; (3) **grande banque contre autres**, où « grande » = banque émettrice dans le quantile `fairness.big_bank_quantile` du nombre de transactions émises, calculé **sur le train** ; avec `fairlearn.metrics.MetricFrame` :
taux d'alerte (`selection_rate`) et rappel par groupe, différence et rapport entre le plus haut et le plus bas.
Écrire `reports/fairness.json` et le résumé dans la fiche modèle. Documenter la limite : aucun attribut sensible réel dans des données synthétiques.

### 10.3 `MODEL_CARD.md` (généré en partie par `scripts/make_model_card.py`, complété à la main)
Sections : usage prévu ; **usages interdits** (décision automatique, accusation d'une personne, usage hors jeu synthétique) ; données (source, licence, période) ; métriques (valid/test, K, comparaison à la référence) ; explicabilité (global et exemple local) ; analyse d'écart entre groupes ; limites (données synthétiques, labels de générateur, dérive) ; revue humaine obligatoire ; version du modèle, commit Git et hash des données ; date et responsables.

---

## 11. Service d'inférence (FastAPI)

### 11.1 Export du modèle (`scripts/export_champion.py`)
Charge `models:/aml-risk-model@champion` et écrit dans `artifacts/champion/` :
`model.joblib` (modèle LightGBM natif ou scikit-learn), `preprocessor.joblib` (D9), `feature_schema.json` (liste ordonnée, types, catégories), `threshold.json`,
`model_info.json` (version du registre, commit, hash des données, date, métriques), `reason_templates.yaml`, et `demo_features.parquet` (≈ 2 000 lignes du test dont tous les types de cas, pour la démonstration).
L'API ne dépend donc **pas** du serveur MLflow ni de la bibliothèque `mlflow`.
Ce dossier **n'est pas dans Git** : il est versionné par DVC (`dvc add artifacts/champion`) ; en CI, `scripts/make_mini_champion.py` produit la même arborescence avec un mini-modèle synthétique (D7).

### 11.2 Contrat de l'API (`src/aml/serving/`)

| Méthode et chemin | Rôle | Authentification |
|---|---|---|
| `GET /health` | santé, utilisé par Docker et Kubernetes | non |
| `GET /v1/model-info` | version du modèle, seuil, commit, hash des données | oui |
| `POST /v1/score` | score un vecteur de features, renvoie score, décision d'alerte, 3 motifs | oui |
| `POST /v1/score/batch` | idem pour une liste (limitée à 1 000 éléments) | oui |
| `GET /v1/transactions/{tx_id}/score` | score une transaction de `demo_features.parquet` (mode démonstration) | oui |

- **Schémas Pydantic** générés à partir de `feature_schema.json` (types stricts, valeurs finies, bornes raisonnables). Une charge invalide renvoie 422 avec un message lisible.
- **Authentification** : en-tête `X-API-Key` comparé en temps constant (`secrets.compare_digest`) à la liste `AML_API_KEYS`. Clé absente ou fausse : 401. Aucune clé dans le code ni dans l'image.
- **Réponse de score** : `{"tx_id", "risk_score", "is_alert", "threshold", "reasons": [{"feature","text"}], "model_version"}`.
- **Règle d'alerte (D4)** : `is_alert = risk_score >= threshold` (seuil lu dans `threshold.json`). L'API n'applique **pas** de plafond quotidien : elle voit une seule ligne.
- **Limite assumée (à écrire dans le README)** : l'API reçoit un vecteur de features **déjà calculé**. Elle ne sait pas scorer un virement brut, car les features dépendent de l'historique du compte. Acceptable pour la démonstration sur données historiques ; en vrai, un magasin de features en ligne serait nécessaire.
- **Chargement** au démarrage (événement `lifespan`) ; si le modèle est introuvable, `/health` renvoie 503.
- **Journalisation** : identifiant de requête, durée, version du modèle ; jamais de clé d'API ni de donnée personnelle.
- **Latence** : middleware qui mesure la durée et l'ajoute dans l'en-tête `X-Process-Time-ms`.
- CORS désactivé par défaut (liste d'origines autorisées dans les paramètres).

### 11.3 Tests (`tests/api/`, avec `TestClient`)
401 sans clé ; 401 avec mauvaise clé ; 422 sur charge invalide (champ manquant, type faux, valeur `NaN`) ; 200 sur charge valide avec score dans [0, 1] et 3 motifs au plus ;
`/health` sans clé ; `/v1/model-info` contient une version ; limite du lot ; comportement quand le modèle manque (503). Utiliser un mini-modèle entraîné dans une fixture.

### 11.4 Latence : protocole minimal (D6)
`scripts/latency_check.py` (`httpx` et `threading`, sans Locust), exécutable sur Windows :
1. échauffement de 50 requêtes (ignorées) ;
2. **séquentiel** : 500 appels à `/v1/score` ;
3. **concurrent** : 20 fils × 50 appels ;
4. relever p50, p95, p99, débit et taux d'erreur ; écrire `reports/latency.json` avec la machine, la date et la version du modèle.
Objectif local : p95 ≤ `serving.latency_p95_ms_target`. En CI, seuil indulgent `serving.latency_p95_ms_ci` (machines partagées bruitées). Si l'objectif local n'est pas atteint, l'écrire honnêtement et expliquer pourquoi.
`scripts/load_test.py` (Locust, 50 utilisateurs) reste un **extra**.

---

## 12. Base d'audit et tableau de bord

### 12.1 Base SQLite (`scripts/init_db.py`, `src/aml/alerts/db.py`)

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS alerts (
  alert_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  tx_id          INTEGER NOT NULL,
  account_id     TEXT    NOT NULL,            -- compte émetteur
  scoring_date   TEXT    NOT NULL,            -- jour simulé (ISO 8601)
  risk_score     REAL    NOT NULL CHECK (risk_score BETWEEN 0 AND 1),
  reasons_json   TEXT    NOT NULL,            -- 3 motifs : feature, valeur, contribution SHAP, phrase
  model_version  TEXT    NOT NULL,
  threshold      REAL    NOT NULL,            -- seuil appliqué (D4)
  status         TEXT    NOT NULL DEFAULT 'open'
                 CHECK (status IN ('open','in_investigation','closed')),
  created_at     TEXT    NOT NULL,
  UNIQUE (tx_id, model_version)
);

CREATE TABLE IF NOT EXISTS decisions (        -- journal en ajout seulement
  decision_id    INTEGER PRIMARY KEY AUTOINCREMENT,
  alert_id       INTEGER NOT NULL REFERENCES alerts(alert_id),
  analyst_id     TEXT    NOT NULL,
  decision       TEXT    NOT NULL
                 CHECK (decision IN ('accepted','rejected','needs_investigation')),
  comment        TEXT,
  model_version  TEXT    NOT NULL,
  decided_at     TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_runs (        -- une ligne par jour rejoué (traçabilité de la règle D4)
  scoring_date      TEXT PRIMARY KEY,
  model_version     TEXT NOT NULL,
  n_scored          INTEGER NOT NULL,
  n_above_threshold INTEGER NOT NULL,
  n_alerts          INTEGER NOT NULL,           -- après plafond K
  n_overflow        INTEGER NOT NULL,           -- au-dessus du seuil mais au-delà de K
  created_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS drift_reports (
  report_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  report_date    TEXT NOT NULL,
  drift_share    REAL NOT NULL,
  recall_at_k    REAL,                        -- NULL tant que les labels ne sont pas connus
  status         TEXT NOT NULL CHECK (status IN ('ok','warning','retrain_recommended')),
  html_path      TEXT,
  created_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_alerts_date_score ON alerts(scoring_date, risk_score DESC);
CREATE INDEX IF NOT EXISTS idx_decisions_alert   ON decisions(alert_id);

CREATE VIEW IF NOT EXISTS alerts_current AS
SELECT a.*, d.decision AS last_decision, d.analyst_id AS last_analyst, d.decided_at AS last_decided_at
FROM alerts a
LEFT JOIN decisions d ON d.decision_id = (
  SELECT MAX(decision_id) FROM decisions WHERE alert_id = a.alert_id
);
```

Aucune décision n'est jamais modifiée ni supprimée : une nouvelle décision s'ajoute. Le statut `status` de l'alerte est mis à jour par le service (`needs_investigation` → `in_investigation`, `accepted`/`rejected` → `closed`) dans la **même transaction SQL** que l'insertion de la décision.
`repository.py` expose des fonctions (`insert_alerts`, `list_alerts`, `add_decision`, `get_alert`, `get_account_history`) ; l'interface ne fait **jamais** de SQL directement. Tests sur une base `:memory:`.

### 12.2 Tableau de bord Streamlit (`src/aml/ui/`), en français

**V1 (obligatoire)**
- **File d'alertes** : classée par risque décroissant, filtres (jour, statut, score minimal), pagination.
- **Vue par compte** : comptes émetteurs classés par score maximal sur les N derniers jours, avec nombre d'alertes et dernier statut ; un clic ouvre les alertes du compte.
- **Détail d'une alerte** : transaction, score, **trois motifs** en phrases, version du modèle, historique récent du compte, formulaire de décision (identifiant d'analyste, décision, commentaire) → écriture dans `decisions`.
- **Surveillance** : dernier rapport de dérive, statut, courbe de la part de variables en dérive, lien vers le rapport Evidently.
- **Modèle** : version, métriques, seuil, commit, lien vers la fiche modèle.
- La **version du modèle** est affichée sur chaque page (bandeau).
- Bandeau permanent : « Ces alertes sont des signaux statistiques à vérifier, pas des preuves d'irrégularité. Toute décision relève de l'analyste. »

**Rôle de l'API dans l'interface (D4)** : l'interface lit les alertes, décisions et rapports dans **SQLite**. Elle appelle l'API seulement pour (1) afficher la version et le seuil du modèle (`/v1/model-info`), (2) un bouton « re-scorer » sur le détail d'une alerte, (3) l'indicateur de santé. L'interface n'écrit jamais d'alerte : c'est le flux quotidien qui le fait.

**Gestion des erreurs et du mode hors ligne** : si l'API est injoignable, l'interface reste utilisable en **lecture** sur les alertes déjà stockées (SQLite) et affiche un message clair ; si la base est absente, afficher une aide à l'initialisation. Aucune trace d'exception brute pour l'utilisateur.

**V2 (si le temps le permet)** : visualisation du sous-graphe autour d'un compte (NetworkX et Plotly, ou pyvis), historique détaillé d'un compte.

---

## 13. Orchestration (Prefect v3, `src/aml/flows/`)

**`daily_scoring_flow(day: date)`**, tâches avec `retries=2` et délai :
1. `load_day` : lit les lignes du jour dans `data/processed/test.parquet` (simulation de la production),
2. `check_input` : validation Pandera légère, **échec si le jour est vide ou invalide**,
3. `score` : appelle le modèle exporté (bibliothèque locale, sans HTTP) ; **règle D4** : les transactions avec `risk_score ≥ threshold`, triées par score décroissant, **plafonnées à K** ; le surplus est compté dans `daily_runs.n_overflow`,
4. `write_alerts` : insertion idempotente dans SQLite (contrainte `UNIQUE (tx_id, model_version)`) et écriture de la ligne `daily_runs`,
5. `drift_check` : appelle `monitoring.drift` (section 14), écrit dans `drift_reports`,
6. `maybe_trigger_retrain` : si le statut est `retrain_recommended`, **crée seulement une recommandation** (pas de réentraînement silencieux).

**`retrain_flow`** : `dvc repro` → `scripts/run_experiments.py` (version courte) → `promote.py`. Si la promotion échoue, l'ancien `champion` reste en place. Chaque exécution laisse une trace.

Planification : `daily_scoring_flow.serve(name="aml-daily", cron="0 2 * * *")` pour la démonstration (vérifier la syntaxe dans la documentation de la version installée).
Commande de rejeu : `python -m aml.flows.daily_scoring --from 2022-09-10 --to 2022-09-14`.

---

## 14. Surveillance (Evidently, `src/aml/monitoring/`)

- **Référence** : échantillon (`monitoring.reference_sample`) du jeu d'entraînement. **Courant** : les features des derniers jours scorés.
- **Dérive des données** : part de variables dérivées et valeurs de test statistique par variable ; rapport HTML dans `reports/drift/<date>.html`. Utiliser l'API de la version installée d'Evidently (les imports ont changé entre versions).
- **Dérive de performance** : le label n'est connu qu'après `split.label_delay` (D8). À cette date, calculer `recall_at_k` sur les jours dont les labels sont désormais disponibles et le comparer à celui du test.
- **Politique d'alerte (`policy.py`, testée)** :
  - `ok` : part de dérive < `drift_share_threshold` ;
  - `warning` : part ≥ seuil un jour ;
  - `retrain_recommended` : part ≥ seuil pendant `consecutive_days` jours consécutifs, **ou** baisse relative du rappel > `recall_drop_rel`.
- **`scripts/simulate_drift.py`** : fabrique un « mauvais mois » reproductible (par exemple montants ×3 et changement de la répartition des formats de paiement) pour démontrer en direct une alerte, puis la procédure de réentraînement et le retour arrière.
- **`docs/retraining_policy.md`** : quand réentraîner, qui valide, critères de promotion, procédure de retour arrière, et pourquoi on ne réentraîne pas à chaque alerte isolée.

---

## 15. Conteneurs et Kubernetes

### 15.1 `Dockerfile.api` (ordre pensé pour le cache)

```dockerfile
FROM python:3.11-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

# 1) dépendances d'abord : cette couche est réutilisée tant que requirements-api.txt ne change pas
COPY requirements-api.txt .
RUN pip install --no-cache-dir -r requirements-api.txt

# 2) code et modèle exporté ensuite
COPY src/ ./src/
COPY artifacts/champion/ ./artifacts/champion/
COPY pyproject.toml .
RUN pip install --no-cache-dir --no-deps .

RUN useradd --create-home appuser
USER appuser
ENV AML_MODEL_DIR=/app/artifacts/champion
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health').status==200 else 1)"
CMD ["uvicorn", "aml.serving.app:app", "--host", "0.0.0.0", "--port", "8000"]
```
Un `pyproject.toml` minimal à la racine (paquet `aml` situé dans `src/`) est **obligatoire** pour que `import aml` fonctionne partout (local avec `pip install -e .`, Docker, CI).
`requirements-api.txt` contient uniquement ce que l'API utilise (fastapi, uvicorn, pydantic, pandas, pyarrow, joblib, lightgbm, shap, pyyaml). **Pas** de mlflow, flaml, evidently, streamlit.
`.dockerignore` exclut `data/`, `mlflow/`, `.git`, `reports/`, `tests/`, `.dvc/`.

### 15.2 `Dockerfile.ui` : même structure, dépendances `requirements-ui.txt` (streamlit, pandas, requests, plotly), commande `streamlit run src/aml/ui/dashboard.py --server.port 8501 --server.address 0.0.0.0`.

### 15.3 `docker-compose.yml`
Services : `api` (8000), `ui` (8501, dépend de `api`, monte `data/app` en volume pour partager la base SQLite), `mlflow` (5000, optionnel), `prefect` (optionnel).
Variables lues depuis `.env`. Aucun secret en clair.
Test à écrire (tâche `python scripts/tasks.py docker-smoke`) : construire, démarrer, attendre `/health` (avec `httpx`, pas de `curl`), un appel authentifié à `/v1/score`, lancer `latency_check.py` en version courte, arrêter.

### 15.4 Kubernetes avec kind (`k8s/`), à faire **après** que l'application est stable
- `kind-config.yaml` : un nœud, correspondance de port (`extraPortMappings`) pour exposer le service en NodePort.
- `namespace.yaml`, `configmap.yaml` (paramètres non secrets), `secret.example.yaml` (modèle ; **le vrai secret n'est jamais commité**).
- `deployment-api.yaml` : 2 réplicas, `readinessProbe` et `livenessProbe` sur `/health`, `resources.requests` et `limits`,
  stratégie `RollingUpdate` avec `maxUnavailable: 0` et `maxSurge: 1`, image étiquetée `aml-api:<version_modèle>-<sha_git>`, `imagePullPolicy: IfNotPresent`.
- `service-api.yaml` (NodePort), `deployment-ui.yaml` et `service-ui.yaml` (optionnels).
- Commandes (tâches de `scripts/tasks.py`, sous Windows via Docker Desktop) : `kind create cluster --config k8s/kind-config.yaml`, `docker build ...`, `kind load docker-image ...`, `kubectl apply -f k8s/`, `kubectl rollout status`, mise à jour vers une nouvelle image, puis **`kubectl rollout undo`** pour démontrer le retour arrière.

---

## 16. CI/CD (`.github/workflows/ci.yml`)

Déclenchement : `push` et `pull_request`.
Jobs :
1. **lint-test** : Python 3.11, cache pip, installation de `requirements-dev.txt`, `ruff check`, `pytest -q` (données synthétiques, **sans** `dvc pull`).
2. **metrics-gate** : lance `scripts/check_metrics.py`, qui lit `reports/metrics.json` (suivi par Git) et **échoue** si `recall_at_k` < `gate.min_recall_at_k_test` (D10). Le job est ignoré tant que le fichier n'existe pas ; après le J1, un seuil `null` fait échouer le job. Une régression de métrique bloque donc la fusion.
3. **docker-build** : exécute `scripts/make_mini_champion.py` (D7), construit `Dockerfile.api`, démarre le conteneur, attend `/health`, appelle `/v1/score` avec une clé de test, lance `latency_check.py` en version courte (seuil `serving.latency_p95_ms_ci`), puis arrête. Pas de publication d'image.
Aucun secret réel ; les clés de test sont des variables du workflow.

---

## 17. Tests : vue d'ensemble

| Zone | Fichiers | Ce qui est vérifié |
|---|---|---|
| Données | `unit/test_schemas.py`, `test_split.py` | schéma, violations, découpage sans chevauchement |
| Features | `unit/test_features_causal.py` | causalité, insensibilité au futur et au label |
| Métriques | `unit/test_metrics.py` | recall/precision@K, seuil de budget |
| Modèles | `unit/test_promote_gate.py` | refus d'un mauvais modèle, retour arrière |
| Explications | `unit/test_reasons.py` | 3 motifs, phrase pour chaque feature |
| Alertes | `unit/test_repository.py` | insertion idempotente, journal en ajout seul, vue `alerts_current` |
| Surveillance | `unit/test_policy.py` | `ok`/`warning`/`retrain_recommended` |
| API | `api/test_api.py` | 401, 422, 200, 503, lots, latence présente |
| Intégration | `integration/test_pipeline_smoke.py` | pipeline complet sur 5 000 lignes synthétiques |
| Règle d'alerte | `unit/test_alert_rule.py` | même décision pour l'API, le flux quotidien (plafond K) et la base |
| Queue et circuits | `unit/test_ingest_tail.py`, `test_circuits.py` | `end_date` exclut la queue ; analyse des motifs ; circuits coupés comptés |
| Délais | `unit/test_label_delay.py` | `split.label_delay` identique pour le trou du découpage et la surveillance |
| Seuils nuls | `unit/test_gate_null.py` | `promote.py` et `check_metrics.py` refusent si le seuil est `null` |

`conftest.py` génère un petit jeu synthétique **reproductible** (graine fixe) avec quelques circuits injectés (boucles A→B→C→A) pour que le modèle ait quelque chose à apprendre.

---

## 18. Sécurité et conformité (loi 09-08)

- Données **synthétiques** uniquement ; aucune donnée personnelle réelle dans le dépôt. Si des identifiants réels apparaissaient un jour, la pseudonymisation serait un livrable à part entière.
- Secrets dans `.env` (hors Git) ; `.env.example` versionné ; `gitleaks` ou équivalent en `pre-commit` (optionnel).
- API : authentification par clé, validation stricte, limite de taille des lots, journaux sans donnée sensible, CORS fermé par défaut.
- Revue humaine obligatoire, tracée dans `decisions`. Aucune action automatique sur un compte.
- Langage prudent partout (« signal à vérifier », jamais « coupable » ou « blanchisseur »).
- `docs/compliance.md` : finalité, minimisation, base légale supposée, durée de conservation, droits des personnes, limites du projet.
- `docs/DATA_CARD.md` : source, licence, **date de téléchargement**, hash DVC, période couverte, nature synthétique, limites.

---

## 19. Documentation à produire

- **README.md** : objectif, schéma d'architecture (le diagramme de la section 3), prérequis, installation, commandes (`python scripts/tasks.py ...`), reproduction pas à pas (`git clone`, `dvc pull`, `dvc repro`), démonstration, structure, résultats chiffrés, limites.
  Il contient **obligatoirement** une section « Déclaration d'usage d'un assistant d'IA » indiquant à quelles étapes un assistant a servi (voir `docs/ai_usage.md`).
  Il cite aussi les notebooks ou projets publics repris pour la partie modélisation, le cas échéant.
- **docs/framing.md** : problème métier, métrique, K justifié, critère de succès chiffré, référence obtenue.
- **docs/architecture.md** : architecture **telle qu'implémentée** (fait foi, D12), choix techniques, mesures de `bench_features.py` et écarts justifiés par rapport à `ARCHITECTURE.md`.
- **docs/decisions.md** : journal des décisions prises en cours de route (date, choix, raison).
- **docs/demo_script.md** : déroulé minuté de la soutenance de 20 minutes (voir section 21).
- **MODEL_CARD.md**, **docs/DATA_CARD.md**, **docs/retraining_policy.md**, **docs/compliance.md**.

### `scripts/tasks.py` (D11) : tâches minimales, identiques sous Windows et Linux
`setup`, `lint`, `test`, `audit`, `data` (`dvc pull`), `repro` (`dvc repro`), `experiments`, `promote`, `rollback --version N`, `export`, `api`, `ui`, `mlflow`, `flow`, `drift-demo`, `latency`, `docker-build`, `docker-up`, `docker-smoke`, `kind-up`, `kind-deploy`, `kind-undo`, `clean`.
Un `Makefile` facultatif peut seulement relayer vers ces commandes.

---

## 20. Plan d'implémentation par phases (correspond aux jalons)

**Phase 0 : Mise en place** (semaine 1)
Dépôt Git, arborescence, `pyproject.toml`, environnement virtuel, `requirements*.txt` pinés, `ruff` et `pre-commit`, `.gitignore`, DVC initialisé avec un remote **accessible hors du PC** (D3), `scripts/tasks.py`, README squelette, `scripts/audit_dataset.py` copié.
*Terminé quand :* `python scripts/tasks.py setup lint test` passe sur un dépôt quasi vide ; `dvc status` fonctionne ; `dvc push` puis `dvc pull` dans un dossier vide fonctionnent.

**Phase 1 : Audit et cadrage** (semaines 1 à 3, **jalon J1**)
Télécharger les deux fichiers (`HI-Small_Trans.csv`, `HI-Small_Patterns.txt`), `dvc add`, lancer l'audit : `python scripts/audit_dataset.py data/raw/HI-Small_Trans.csv` (le rapport est écrit dans `docs/audit_report.md`).
À partir du rapport : renseigner `config/columns.yaml` et `docs/DATA_CARD.md` ; décider IBM AML ou PaySim ; **trancher la queue (D1)** et fixer `data.end_date` ; fixer K (D4).
Implémenter `ingest`, `circuits`, `split` (la fonction `temporal_split`) et l'étape `baseline` (D5) ; mesurer la référence ; fixer le critère de succès, `gate.min_recall_at_k_valid` et `gate.min_recall_at_k_test` ; écrire `docs/framing.md` (dont : « on note des transactions, on évalue aussi par circuit ») ; ajuster `params.yaml`.
*Terminé quand :* données versionnées et récupérables par `dvc pull` ailleurs, rapport d'audit commité, queue tranchée, K fixé, référence chiffrée, critère de succès écrit.

**Phase 2 : Pipeline de données** (semaines 4 à 5)
`validate`, `features` (fenêtres puis graphe léger), `split`, tests de causalité et de découpage.
*Terminé quand :* `dvc repro` produit `train/valid/test.parquet` ; tous les tests de la section 7.3 et 8 passent.

**Phase 3 : Modélisation et MLflow** (semaines 6 à 7, **jalon J2**)
`train`, `evaluate`, `metrics`, `lineage`, `run_experiments`, `promote`, `rollback`, FLAML.
*Terminé quand :* ≥ 15 runs comparables dans MLflow ; un modèle enregistré et promu par alias `champion` ; un mauvais modèle est **refusé** par `promote.py` ; retour arrière démontré ; `dvc repro` rejouable ; le lien Git/DVC visible dans les tags.

**Phase 4 : Explicabilité et équité** (semaine 8)
`shap_explainer`, `reasons`, `fairness`, `MODEL_CARD.md`.
*Terminé quand :* chaque alerte a trois motifs en français ; rapports SHAP et équité générés ; fiche modèle complète.

**Phase 5 : Service et conteneur** (semaines 8 à 9)
`export_champion`, API, tests d'API, `Dockerfile.api`, `docker-smoke`.
*Terminé quand :* tests d'API verts ; conteneur démarré et testé ; latence mesurée.

**Phase 6 : Base d'audit, tableau de bord, CI** (semaines 10 à 11, **jalon J3**)
SQLite, repository, Streamlit V1, `Dockerfile.ui`, `docker-compose.yml`, GitHub Actions.
*Terminé quand :* un analyste peut parcourir les alertes, lire les motifs et enregistrer une décision tracée ; le mode hors ligne fonctionne ; la CI est verte.

**Phase 7 : Orchestration et surveillance** (semaine 12)
Prefect (`daily_scoring_flow`, `retrain_flow`), Evidently, `policy.py`, `simulate_drift.py`, `docs/retraining_policy.md`. **Gel du périmètre.**
*Terminé quand :* une dérive simulée déclenche l'alerte `retrain_recommended` et la procédure de réentraînement et de retour arrière est démontrable.

**Phase 8 : Kubernetes, documentation, soutenance** (semaines 13 à 14, **jalon J4**)
Manifests kind, `rollout undo`, README final, schémas, `docs/demo_script.md`, répétitions, test de charge Locust si le temps le permet.
*Terminé quand :* le déroulé de 20 minutes passe à froid sur une machine propre.

---

## 21. Soutenance de 20 minutes (à préparer dès la phase 3)

| Temps | Contenu |
|---|---|
| 3 min | Problème, métrique, critère de succès. Aucun code. |
| 4 min | En direct : `dvc repro` (cache), comparaison des runs MLflow, promotion refusée puis acceptée d'un modèle, retour arrière |
| 4 min | Tableau de bord vu par l'analyste, avec **une erreur provoquée volontairement** (API arrêtée, charge invalide) |
| 3 min | Dérive simulée, alerte, procédure de réentraînement |
| 2 min | Explication d'une alerte (trois motifs) et fiche modèle |
| 4 min | Questions : chacun des trois membres doit pouvoir expliquer **n'importe quelle partie du dépôt** |

---

## 22. Correspondance avec le barème (20 points) et liste de contrôle finale

| Critère | Pts | Preuves dans le dépôt |
|---|---|---|
| Reproductibilité | 3 | Git régulier, DVC, `requirements` figés, `dvc repro` rejouable par l'enseignant, cache démontré |
| Traçabilité | 3 | ≥ 15 runs MLflow, registre, alias `champion`, retour arrière, tags Git/DVC |
| Pertinence du modèle | 3 | Métrique adaptée (rappel/précision à K, PR-AUC), référence simple, découpage temporel honnête, limites des données synthétiques |
| Industrialisation | 3 | Docker, API, tests automatisés, latence mesurée, Kubernetes, CI |
| Surveillance | 2 | Dérive, seuils, politique et procédure de réentraînement, simulation de dérive |
| Responsabilité | 2 | SHAP global et local, écart entre groupes, fiche modèle, loi 09-08, revue humaine |
| Interface | 2 | Tableau de bord utilisable, gestion d'erreurs et hors ligne, version du modèle affichée |
| Documentation et soutenance | 2 | README, schéma d'architecture, déroulé de démonstration, déclaration d'usage d'IA |

**Avant de rendre**, vérifier :
- [ ] `git clone` + `dvc pull` + `dvc repro` fonctionnent sur une machine propre (remote hors du PC, D3).
- [ ] La queue du jeu est tranchée et documentée (D1) ; la règle d'alerte est la même partout (D4).
- [ ] `python scripts/tasks.py test lint` verts ; CI verte.
- [ ] Au moins 15 runs MLflow comparables ; alias `champion` défini ; `rollback.py` testé.
- [ ] Aucun secret, aucune donnée réelle, aucun CSV brut dans Git.
- [ ] Le README déclare l'usage d'un assistant d'IA, cite les sources reprises et rappelle que les données sont synthétiques.
- [ ] Les trois membres ont relu et savent expliquer chaque module.
- [ ] La fiche modèle précise usages interdits, revue humaine et limites.
- [ ] Le texte de l'interface et des rapports reste prudent : une anomalie statistique n'est pas une irrégularité.
