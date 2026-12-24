# Rôle du projet AML Intelligence

## En une phrase

AML Intelligence aide une cellule de conformité à **prioriser les virements à revoir**. Le modèle note chaque transaction, propose des alertes et explique ses motifs. Un analyste lit l'alerte et **décide**. Aucune décision n'est prise automatiquement.

## Le problème

Une banque reçoit un très grand nombre de virements. Une petite équipe d'analystes ne peut pas tous les examiner. Il faut donc un classement : quelles transactions méritent d'être regardées en premier, dans la limite du travail possible chaque jour.

Dans ce projet, cette limite est **K = 300 alertes par jour**. Ce chiffre correspond à une cellule de trois analystes. Même un classement parfait ne peut pas retrouver tous les cas du jour : avec 442 positifs le jour de test, le rappel maximal atteignable reste d'environ 67,9 %.

Le sujet pédagogique est le n°20 : « Détection de circuits de blanchiment sur des virements ». Le modèle note des **transactions**. Les circuits du fichier de motifs servent seulement à l'évaluation, jamais comme variable ni comme label d'entraînement.

## Ce que le système fait

1. Il lit les virements du jeu synthétique IBM AML HI-Small.
2. Il calcule des variables **causales** : seules les informations déjà connues au moment du virement sont utilisées.
3. Il entraîne un modèle sur le passé, le calibre sur la validation, puis l'évalue une seule fois sur le test.
4. Il attribue à chaque transaction un score de risque.
5. Il retient comme alertes les scores au-dessus du seuil, plafonnés à 300 par jour dans le flux quotidien.
6. Il explique chaque alerte par au plus trois motifs en français.
7. Il affiche la file d'alertes dans une console React, y compris sur téléphone et tablette.
8. Il montre le voisinage des comptes autour du virement, limité aux transferts déjà connus à cet instant.
9. Il produit un rapport d'investigation et permet d'ouvrir un dossier suivi jusqu'à la clôture.
10. Il enregistre la décision de l'analyste dans une base SQLite, en ajout seul : `needs_investigation`, `accepted` ou `rejected`.

La production est simulée. Le jeu de test est rejoué jour par jour. Les features du test sont précalculées. L'API reçoit un vecteur de features déjà calculé : elle ne score pas un virement brut, car le score dépend de l'historique du compte.

## Ce que le système ne fait pas

- Il ne bloque aucun compte.
- Il n'accuse aucune personne.
- Il ne remplace pas l'analyste.
- Il ne traite pas de clients réels.
- Il ne prouve pas un blanchiment. Une alerte est un **signal statistique** à vérifier.

Les données et les labels sont synthétiques. Un usage hors de ce jeu demanderait une nouvelle validation.

## Qui fait quoi

| Acteur | Rôle |
|---|---|
| Le modèle | Propose un score, un rang et des motifs. |
| L'analyste | Lit l'alerte, examine le voisinage, ouvre un dossier si besoin, puis enregistre une décision. |
| La plateforme MLOps | Rend le calcul reproductible, trace les expériences, sert le champion, surveille la dérive et permet un retour arrière. |

Le modèle **propose**. L'analyste **décide**.

## Parcours d'une alerte

```mermaid
flowchart LR
  TX[Virement] --> FEAT[Features causales]
  FEAT --> SCORE[Score du champion]
  SCORE --> RULE[Seuil puis plafond K = 300]
  RULE --> ALERT[Alerte et trois motifs]
  ALERT --> UI[Console analyste]
  UI --> DEC[Décision tracée]
```

L'analyste ouvre la console, choisit une alerte, lit le détail, les motifs et le voisinage, puis saisit son identifiant avant d'enregistrer une décision ou d'ouvrir un dossier. Si l'API est arrêtée, la console affiche un message clair.

## Rôle MLOps

Le projet n'est pas seulement un modèle. Il montre comment un modèle est **industrialisé** :

- les données sont suivies par DVC, hors Git ;
- les expériences sont comparées dans MLflow ;
- un candidat trop faible est refusé à la promotion ;
- le champion exporté est servi par FastAPI, sans dépendre de MLflow au moment du score ;
- les tests, le lint, le contrôle de métriques et le smoke Docker tournent en CI ;
- la dérive peut recommander un réentraînement, sans le lancer toute seule ;
- Docker et kind montrent le service conteneurisé.

Le dépôt public est `https://github.com/EGP-25/projet-mlops`. La CI GitHub du dernier commit est verte.

## Résultat utile à retenir

Sur le test, le champion XGBoost (version 2) retrouve davantage de cas dans les 300 alertes quotidiennes que la référence simple :

| Modèle | recall_at_k test | precision_at_k test | pr_auc test |
|---|---|---|---|
| baseline_v0 | 0,0136 | 0,0200 | 0,0229 |
| v1 LightGBM | 0,1199 | 0,1767 | 0,0809 |
| v2 XGBoost, champion | 0,4434 | 0,6533 | 0,5064 |

`recall_at_k` est la part des transactions positives retrouvées parmi les K meilleures alertes de chaque jour. `circuit_recall_at_k` du champion vaut 0,7984. Ces chiffres portent sur la période retenue, jusqu'au 10 septembre 2022.

## Limites à dire clairement

- Données synthétiques, pas de clients réels. Un score obtenu ici ne prouve rien pour une banque réelle.
- Sur des données réelles, il resterait à valider les labels d'enquête, la qualité des virements, les variables et les circuits, le seuil et K, la dérive, les écarts entre groupes, les faux positifs, et le cadre légal. Détail : `MODEL_CARD.md`.
- Pas de magasin de features en ligne.
- La cible locale de latence p95 ≤ 100 ms n'est pas tenue sur le protocole complet.
- Le remote DVC actuel est le dossier OneDrive de la machine de développement.
- Les résultats varient beaucoup selon le jour : `recall_at_k` 0,2043 le 2022-09-09, 0,4434 le 2022-09-10.

## Où lire ensuite

- `README.md` : installation, commandes, résultats.
- `docs/framing.md` : problème, K, métriques, critère de succès.
- `MODEL_CARD.md` : usage prévu, usages interdits, métriques.
- `docs/compliance.md` : finalité et limites de conformité.
- `docs/architecture.md` : fonctionnement réel du code.
- `docs/demo_script.md` : déroulé de soutenance.
