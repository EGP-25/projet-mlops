# Plan d'évolution de la plateforme AML

Date : 2026-12-24. Phase 0 uniquement. Aucun code, aucune donnée source, aucun artefact du champion et aucun fichier de métriques officielles n'ont été modifiés.

Ce document décrit l'existant, les écarts avec une plateforme d'investigation, et l'ordre des phases suivantes. Les décisions déjà prises restent en vigueur :

- le champion LightGBM est conservé ;
- `reports/metrics.json` n'est pas réécrit ;
- `predict_proba` n'est pas une probabilité fiable ;
- le classement par score brut reste une variante expérimentale, non promue.

Sources relues : `docs/architecture.md`, `docs/ml_overfitting_audit.md`, `docs/ml_calibration_ranking_audit.md`, le code de `src/aml`, la console `web/`, et les tests.

## 1. Architecture actuelle

La chaîne MLOps est déjà en place :

1. `ingest` lit `HI-Small_Trans.csv` et coupe la queue après le 10 septembre 2022.
2. `circuits` associe `HI-Small_Patterns.txt` pour l'évaluation seulement.
3. `validate`, `features` causales, `split` temporel avec trou de 24 h.
4. `train` apprend sur le train et choisit le seuil sur la validation.
5. `evaluate` lit le test une fois et écrit `reports/metrics.json`.
6. Le scoring quotidien relit `data/processed/test.parquet`, écrit SQLite, et la console React lit FastAPI.

Le modèle servi est le champion 1. Le score stocké est `predict_proba[:, 1]`. La règle d'alerte garde les scores au-dessus du seuil, puis plafonne à K = 300. Le seuil vaut environ `0.9999999999994671`.

Métriques officielles du champion, inchangées :

| Mesure | Valeur |
|---|---|
| ROC AUC train, recalculé dans l'audit | 0,9589 |
| ROC AUC validation | 0,8787 |
| ROC AUC test | 0,9148 |
| Recall@K test | 0,1199 |
| Precision@K test | 0,1767 |
| PR-AUC test | 0,0809 |
| Recall circuit test | 0,2742 |

## 2. Fonctionnalités déjà présentes

### 2.1 Explicabilité

SHAP est déjà branché, sans nouvelle dépendance. `shap==0.51.0` est dans `requirements.txt`.

- `src/aml/explain/shap_explainer.py` calcule les contributions locales avec `TreeExplainer`.
- En cas d'échec, un repli multiplie l'importance du modèle par l'écart à la médiane. Ce repli n'est pas une valeur SHAP.
- `src/aml/explain/reasons.py` et `config/reason_templates.yaml` traduisent au plus trois contributions positives en phrases françaises neutres.
- Le scoring quotidien calcule SHAP seulement pour les alertes retenues.
- `scripts/shap_global.py` produit `reports/shap_global.png` : moyenne des valeurs SHAP absolues sur 2 000 lignes du test.
- La console affiche les textes des motifs. Elle n'affiche pas la valeur SHAP, ni un graphique des contributions, ni une comparaison avec l'historique du compte.
- Le re-score d'une alerte rappelle `score_frame` et peut recalculer les motifs.

Limite déjà vraie : une contribution SHAP décrit le modèle. Elle ne prouve pas un blanchiment et n'établit pas une cause.

### 2.2 Investigation de graphe

NetworkX est déjà une dépendance, utilisée pour les features de cycles et pour le voisinage.

- `src/aml/explain/neighborhood.py` construit un voisinage causal : fenêtre `features.graph_window` = 72 h, arrêtée à l'horodatage du virement.
- Plafonds dans `params.yaml` : 2 sauts, 24 nœuds, 40 liens, 8 cycles.
- Les comptes sont des nœuds. Les liens agrègent les virements d'un couple, avec le montant cumulé et jusqu'à trois `tx_id`.
- Les cycles courts qui touchent l'émetteur ou le bénéficiaire sont listés.
- `web/src/GraphView.tsx` dessine le voisinage en SVG. La liste des liens montre le nombre de virements et le montant. Les dates ne sont pas affichées sur chaque relation.
- `src/aml/explain/report.py` produit un rapport JSON et HTML, avec un avertissement explicite : le rapport n'est pas une preuve.

Ce voisinage n'est pas encore un moteur d'investigation de circuits. Il ne calcule pas de centralité, ne cherche pas de chemins au-delà du voisinage, ne marque pas les comptes intermédiaires, et ne relie pas une alerte à un circuit du fichier de motifs. Ce dernier point est volontaire aujourd'hui : les motifs IBM servent à l'évaluation, pas au score.

### 2.3 Alertes, dossiers et console

La console a déjà un rail, une vue d'ensemble, une file d'alertes, un journal, des comptes, des dossiers, la surveillance et la fiche modèle.

Présent :

- filtres d'état sur la file : à traiter, en investigation, clôturée ;
- recherche locale sur la page chargée, par identifiant d'alerte, `tx_id` ou compte émetteur ;
- détail d'alerte : transaction, compte émetteur, jour, score, motifs, voisinage, décisions ;
- re-score, rapport, ouverture de dossier ;
- dossiers avec statuts `open`, `assigned`, `investigating`, `escalated`, `closed` ;
- journal d'événements en ajout seul ;
- décisions `needs_investigation`, `accepted`, `rejected` ;
- clé d'API, comparaison à temps constant ;
- bandeau : les alertes sont des signaux à vérifier.

Absent ou incomplet par rapport à la cible d'investigation :

- la file n'affiche ni compte destinataire, ni montant, ni score brut, ni priorité ;
- le score affiché passe par `toFixed(3)`, donc les 300 alertes du jour de test s'affichent `1.000` ;
- la vue globale ne montre ni montants d'alertes, ni répartition par priorité, ni statistiques de circuits ;
- l'historique de compte ne contient que d'autres alertes, pas les virements du compte ;
- un dossier est créé avec une seule alerte. La table `case_alerts` peut en contenir plusieurs, mais aucune route n'ajoute une seconde alerte ;
- l'action `note` existe dans l'API. La console n'a pas de saisie d'observation ;
- les statuts demandés « nouvelle », « en attente » ne correspondent pas exactement aux statuts actuels ;
- la recherche ne interroge pas toute la base : elle filtre la page déjà chargée.

### 2.4 Qualité déjà en place

- Features causales, tests de troncature, de futur et de permutation du label.
- DVC, MLflow, promotion, export du champion, CI.
- SQLite d'audit, décisions en ajout seul.
- Tests unitaires, tests API de console, test de voisinage qui refuse un virement futur.
- Journalisation par `config/logging.yaml`.
- Mesure de latence documentée : la cible p95 100 ms n'est pas tenue sous charge.

## 3. Écarts par axe

| Axe | Déjà utilisable | Écart principal | Risque si on ajoute trop |
|---|---|---|---|
| XAI | SHAP local, trois motifs, image globale | Pas de graphique individuel, pas d'historique de compte, SHAP global calculé sur le test | Présenter SHAP comme une preuve |
| Circuits | Voisinage causal NetworkX, cycles courts, SVG | Pas de chemins, d'intermédiaires, de dates par virement, ni de centralité locale | Étendre le graphe à tout le fichier, ou lire le futur |
| Priorisation | Tri par `risk_score` puis `tx_id` | Score saturé à 1, score brut non stocké, pas de comparaison multicritère branchée | Optimiser sur le test, ou changer les métriques officielles |
| Dashboard | Console analyste complète pour le flux actuel | Colonnes d'alerte incomplètes, montants absents, recherche partielle | Réécrire l'interface au lieu d'étendre les routes |
| Qualité | Tests, causalité, clé d'API | Schéma SQLite incompatible avec un score brut, pas de test du nouveau rang | Fuite temporelle dans le graphe ou dans une priorité calculée après coup |

## 4. Composants réutilisables

À conserver et étendre, sans réécriture :

- `ModelStore` et le champion exporté ;
- `select_daily_alerts`, en ajoutant un ordre secondaire sans changer K ni le seuil officiel tant que la variante n'est pas décidée ;
- `explain_matrix`, `top_reasons`, `reason_templates.yaml` ;
- `neighborhood_for_tx` et `GraphView` ;
- `AlertRepository`, les tables `alerts`, `decisions`, `cases`, `case_events` ;
- les routes `/v1/console` et `web/src/api.ts` ;
- NetworkX, SHAP, FastAPI, SQLite, React, déjà présents.

À ne pas ajouter sans besoin mesuré :

- PostgreSQL : SQLite suffit au volume actuel de 300 alertes par jour simulé ;
- Polars : pandas et PyArrow lisent déjà les Parquet ;
- Plotly : la console dessine déjà en SVG ; une nouvelle bibliothèque graphique n'est pas requise pour la phase suivante ;
- une détection de communautés sur les 5 millions de virements : le voisinage borné est adapté à HI-Small et à la machine actuelle.

## 5. Risques architecturaux

1. **Score saturé.** `alerts.risk_score` a une contrainte `BETWEEN 0 AND 1`. Le score brut du test va d'environ -98 566 à 880. Il ne peut pas être écrit dans `risk_score` sans changer le schéma. La liste est triée par `risk_score DESC, tx_id ASC`. Tant que ce tri reste en place, départager les égalités à 1,0 continue de dépendre de `tx_id`.

2. **Métriques officielles.** `reports/metrics.json` mesure le classement par probabilité. Un nouvel ordre d'affichage ne doit pas réécrire ce fichier. La comparaison des stratégies se fait d'abord sur la validation.

3. **Fuite temporelle.** Toute feature d'investigation doit s'arrêter à l'horodatage du virement scoré. Le voisinage le fait déjà. Un historique de compte, un chemin ou un montant cumulé devra reprendre la même borne. Les labels de test ne doivent servir à aucun réglage.

4. **Circuits d'évaluation.** `circuits.parquet` contient les motifs IBM. Les afficher comme « circuit de blanchiment confirmé » transformerait un label d'évaluation en preuve. L'investigation peut montrer des chaînes observées. Elle ne doit pas présenter le fichier de motifs comme un verdict.

5. **SHAP global sur le test.** `scripts/shap_global.py` lit le test. Pour une figure de soutenance déjà produite, cela décrit le modèle. Pour une nouvelle importance globale destinée à l'analyste, il faudra documenter le jeu utilisé et ne pas s'en servir pour retoucher le champion.

6. **Langage de conformité.** Les statuts de dossier et les décisions ne sont pas une déclaration réglementaire. Tout nouvel écran doit garder cette distinction.

7. **Charge.** Le voisinage relit une fenêtre de `transactions.parquet`. Un calcul de graphe par alerte, borné, est acceptable. Un recalcul global à chaque ouverture de console ne l'est pas.

8. **Volume de la console.** `App.tsx` concentre déjà toutes les vues. Les ajouts doivent rester dans ce fichier ou dans des composants voisins, sans changer le contrat actuel des routes existantes.

## 6. Conception retenue pour la suite

Principes :

- le champion reste le seul modèle de score ;
- le score affiché pour le rang, s'il est branché, sera le score brut, nommé comme score de classement ;
- `predict_proba` pourra rester stocké pour la règle de seuil déjà calibrée, sans être présenté comme une probabilité ;
- SHAP reste une contribution prédictive ;
- le graphe reste causal, borné, et NetworkX suffit ;
- une stratégie multicritère ne sera comparée qu'après le classement par score brut, sur la validation ;
- aucune variante ne remplace le service toute seule.

Ordre imposé par la mission : une phase n'est ouverte qu'après vérification de la précédente.

## 7. Plan d'implémentation priorisé

### Phase 1 — Classement expérimental par score brut

Objectif : ordonner les alertes par le score brut, sans changer le champion ni les métriques officielles.

Conception :

- calculer `raw_score` avec `predict(..., raw_score=True)` ;
- conserver `risk_score` pour le seuil déjà gelé ;
- stocker le score brut dans une nouvelle colonne, car la contrainte actuelle refuse une valeur hors `[0, 1]` ;
- trier l'affichage par score brut décroissant, puis `tx_id` ;
- garder K = 300 et le même lot d'alertes tant que le seuil de probabilité ne change pas. L'audit de calibration a mesuré que ce lot est identique sur validation et sur test. Seul l'ordre change.

Fichiers prévus : `model_store.py`, `scoring.py`, `service.py`, `db.py`, `repository.py`, `console.py`, `web/src/api.ts`, `web/src/App.tsx`, tests de règle d'alerte et de dépôt.

Vérification avant la phase 2 : le champion et `reports/metrics.json` sont inchangés ; la validation montre le gain de tête déjà mesuré ; le test n'est pas utilisé pour choisir la règle.

### Phase 2 — Explicabilité

Objectif : montrer pourquoi le modèle a monté le score, sans parler de preuve.

Conception :

- réutiliser SHAP déjà calculé ;
- afficher les contributions principales, positives et négatives, avec la valeur de la feature ;
- comparer quelques agrégats du compte à son passé strictement antérieur, déjà présent dans les features de fenêtre ;
- garder les phrases neutres ;
- ajouter un texte fixe : corrélation et contribution du modèle, pas causalité ni preuve.

Fichiers prévus : `shap_explainer.py`, `reasons.py`, détail d'alerte dans `console.py` et `App.tsx`, tests de motifs.

### Phase 3 — Moteur d'investigation

Objectif : enrichir le voisinage actuel, sans graphe global.

Conception :

- garder NetworkX, la fenêtre 72 h et les plafonds ;
- exposer les virements individuels avec montant et date, dans la limite causale ;
- marquer les comptes intermédiaires sur les chemins courts entre émetteur et bénéficiaire ;
- compter les destinataires distincts déjà observés avant le virement ;
- lister les autres alertes du même voisinage ;
- ne pas joindre le label de circuit IBM comme conclusion.

Fichiers prévus : `neighborhood.py`, `GraphView.tsx`, route de graphe, `tests/unit/test_neighborhood.py`.

### Phase 4 — Centre d'investigation

Objectif : compléter les dossiers déjà présents.

Conception :

- ajouter une alerte à un dossier existant ;
- saisir une observation via l'action `note` déjà prévue ;
- rapprocher les statuts affichés des états demandés, sans effacer les statuts actuels ;
- conserver le journal en ajout seul ;
- ne pas appeler une clôture « déclaration de blanchiment ».

Fichiers prévus : `db.py`, `repository.py`, `console.py`, `App.tsx`, `tests/api/test_console.py`.

### Phase 5 — Vue analyste

Objectif : compléter le tableau de bord à partir des données déjà servies.

Conception :

- vue globale : volumes, alertes, montants si le détail de transaction est joint, évolution du jour simulé ;
- file : `tx_id`, émetteur, destinataire, montant, date, score de classement, état ;
- recherche côté API sur ces champs ;
- détail : historique de virements du compte, borné à l'instant du score.

La priorité affichée ne sera introduite que si la phase 1 a fixé la règle de classement. Une priorité multicritère reste expérimentale tant que la validation ne l'a pas départagée.

### Phase 6 — Tests, sécurité, documentation

- tests de non-régression du champion, du seuil et des métriques officielles ;
- tests de causalité du voisinage enrichi ;
- tests des dossiers et de la recherche ;
- contrôle que la clé d'API reste exigée ;
- documentation finale demandée : architecture plateforme, XAI, graphes, priorisation, centre d'investigation, tests, limites, guide de soutenance.

## 8. Ce que la phase 0 ne décide pas

La phase 0 ne branche pas le score brut, ne recalcule pas SHAP, et ne modifie pas la console. Elle constate que la plateforme sait déjà scorer, expliquer localement, montrer un voisinage causal et suivre un dossier. Le travail suivant consiste à rendre le classement lisible, puis à approfondir l'explication et l'investigation, sans toucher au champion ni aux données sources.

La première implémentation autorisée après ce rapport est la phase 1, et seulement après validation de ce constat.
