# AML Intelligence

Plateforme de classement de transactions selon un risque de blanchiment. Le modèle propose des alertes, un analyste décide. Aucune décision automatique n'est prise.

Les données utilisées sont **synthétiques** (IBM AML HI-Small). Une alerte est un signal statistique à vérifier, pas une preuve d'irrégularité.

## Architecture

```mermaid
flowchart LR
  RAW[data/raw] --> ING[ingest]
  ING --> CIR[circuits]
  ING --> VAL[validate]
  VAL --> FEAT[features causales]
  FEAT --> SPL[split temporel]
  SPL --> TRN[train]
  TRN --> EVA[evaluate]
  EVA --> API[FastAPI]
  TRN --> PRE[Prefect]
  PRE --> DB[(SQLite)]
  DB --> API
  API --> UI[Console React]
```

La production est simulée en rejouant le jeu de test jour par jour. Les features sont précalculées de façon causale : un test vérifie que tronquer le futur ne change pas les valeurs passées.

L'API reçoit un vecteur de features déjà calculé. Elle ne score pas un virement brut, car les features dépendent de l'historique du compte.

## Prérequis

- Python 3.11
- Node.js 24 et npm, pour la console React
- Git et DVC
- Docker Desktop pour les conteneurs et kind

## Installation

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python scripts/tasks.py setup
```

Copier `.env.example` vers `.env` et remplacer les clés.

## Commandes

Toutes les tâches passent par `python scripts/tasks.py <tâche>` : `setup`, `lint`, `test`, `audit`, `data`, `repro`, `experiments`, `promote`, `rollback --version N`, `export`, `api`, `ui`, `mlflow`, `flow`, `drift-demo`, `latency`, `docker-build`, `docker-up`, `docker-smoke`, `kind-up`, `kind-deploy`, `kind-undo`.

## Reproduction

```powershell
git clone <depot>
dvc pull
dvc repro
```

Le remote DVC par défaut est le dossier OneDrive `aml-dvc-remote`. Sur une autre machine, synchroniser ce dossier puis adapter l'URL :

```powershell
dvc remote modify onedrive url <chemin-local-du-dossier-synchronise>
dvc pull
```

`artifacts/champion` et `artifacts/versions` sont suivis par DVC, pas par Git. Si le remote n'est pas joignable, `docs/DATA_CARD.md` donne la source, les noms de fichiers et les empreintes SHA-256.

La queue du jeu après le 10 septembre 2022 est exclue (`data.end_date`). Le budget d'alertes est K = 300 par jour. La référence `baseline_v0` a un `recall_at_k` test de 0,0136 ; les seuils de promotion sont fixés à ce niveau dans `params.yaml`.

## Démonstration

1. `python scripts/init_db.py`
2. `python scripts/tasks.py api`
3. `python scripts/tasks.py ui`
4. `python -m aml.flows.daily_scoring --from 2022-09-10 --to 2022-09-10`
5. Ouvrir `http://127.0.0.1:5173`

La console React (TypeScript, Vite) lit les alertes via l'API après connexion. L'identifiant de session est celui de l'utilisateur authentifié. Depuis une alerte, l'analyste peut voir le voisinage des comptes, ouvrir un rapport et suivre un dossier. Les listes masquent les identifiants de comptes. Sur téléphone et tablette, une introduction précède la connexion. En démonstration locale, `AML_DEMO_USERS=1` crée `analyste-demo`. Détail : `docs/phase2_privacy_security.md`.

## Structure

Voir `docs/architecture.md` pour l'état implémenté, qui fait foi par rapport à `ARCHITECTURE.md`.

## Résultats

`reports/baseline_metrics.json` contient la référence : `recall_at_k` test = 0,0136, `max_recall_at_k` test = 0,6787, `pr_auc` test = 0,0229.

Le modèle servi est la version 2, un XGBoost. Sur le test (2022-09-10) : `recall_at_k` = 0,4434, `precision_at_k` = 0,6533, `max_recall_at_k` = 0,6787, `pr_auc` = 0,5064 et `circuit_recall_at_k` = 0,7984. La version 1, un LightGBM, obtenait `recall_at_k` = 0,1199 et `pr_auc` = 0,0809. `logreg_full` obtient `recall_at_k` = 0,0656. Détail : `reports/metrics.json`.

La grille MLflow a 20 runs comparables en plus des entraînements principaux. Le choix entre les deux modèles a été fait sur la validation, puis confirmé sur le 2022-09-09, un jour absent des trois jeux, avec une règle fixée avant le calcul : `recall_at_k` 0,2043 pour XGBoost contre 0,0525 pour LightGBM. Les résultats varient beaucoup selon le jour. Détail, surapprentissage et retour arrière : `docs/model_v2_xgboost.md`.

## Limites

- Données et labels synthétiques. Un score obtenu sur HI-Small ne prouve rien pour une banque réelle.
- Sur des données réelles, il resterait à valider les labels issus d'enquêtes, la qualité des virements, la tenue des variables et des circuits hors générateur, le seuil et K selon la capacité réelle des analystes, la dérive sur plusieurs mois, les écarts entre groupes, le taux de faux positifs, et le cadre légal. Détail : `MODEL_CARD.md`.
- Pas de magasin de features en ligne.
- Le remote DVC hors machine passe par le dossier OneDrive `aml-dvc-remote`. L'URL dans `.dvc/config` est le chemin local de ce PC : une autre machine doit le resynchroniser. Le repli reste le retéléchargement vérifié par SHA-256.
- La cible de latence locale p95 ≤ 100 ms n'est pas tenue sous le protocole complet : voir `docs/architecture.md`.
- La CI GitHub doit voir `src/aml/models` : ce dossier n'est plus masqué par la règle `/models/`.

## Déclaration d'usage d'un assistant d'IA

Un assistant d'IA a servi à relire la spécification, implémenter le code, écrire les tests et la documentation. Les choix de queue, de K et de métriques restent ceux de l'équipe, consignés dans `docs/decisions.md`. Détail : `docs/ai_usage.md`.

Aucun notebook public n'a été repris pour la modélisation.
