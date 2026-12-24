# Phase 1 — Classement expérimental par score brut

Date : 2026-12-24. Le champion LightGBM, le seuil, K = 300, les données sources et `reports/metrics.json` n'ont pas été modifiés. Le mode servi par défaut reste le classement officiel.

Cette phase branche le score brut comme ordre expérimental des alertes. Elle ne promeut pas cette variante, et elle ne présente aucun score comme une probabilité de blanchiment.

## 1. Architecture avant

Le service calculait uniquement `predict_proba[:, 1]`. Ce nombre était stocké dans `alerts.risk_score`, contraint à `[0, 1]`, puis utilisé à la fois pour le seuil et pour le tri `risk_score DESC, tx_id ASC`.

Faits déjà mesurés dans `docs/ml_calibration_ranking_audit.md` :

- dès qu'un score brut dépasse environ 36,9, la sigmoïde `float64` vaut exactement 1,0 ;
- le jour de test a 269 scores égaux à 1, dont 221 négatifs ;
- les 300 alertes stockées du 10 septembre 2022 avaient un `risk_score` entre 0,9999999999999971 et 1,0 ;
- la console affichait alors `1.000` pour ces alertes, via `toFixed(3)`.

Conséquence : à l'intérieur du plateau à 1,0, l'ordre visible dépendait de `tx_id`, pas du score brut.

## 2. Architecture après

Deux scores distincts sont conservés.

| Champ | Rôle | Contrainte |
|---|---|---|
| `risk_score` | Score historique `predict_proba[:, 1]`. Sert au seuil déjà gelé. | `CHECK BETWEEN 0 AND 1` inchangé |
| `raw_score` | Score brut LightGBM, `predict(..., raw_score=True)` | `REAL` nullable, sans borne `[0, 1]` |
| `ranking_score` | Valeur utilisée pour ordonner l'affichage | `REAL` nullable, sans borne `[0, 1]` |
| `ranking_method` | `official` ou `raw_score` | texte contrôlé |

Le seuil continue de s'appliquer à `risk_score`. K reste 300. Le départage reste `tx_id` croissant.

Deux modes :

- **Classement officiel** (`official`) : ordre `risk_score` décroissant, puis `tx_id`. C'est le mode par défaut.
- **Classement expérimental** (`raw_score`) : parmi les lignes déjà au-dessus du seuil, ordre `raw_score` décroissant, puis `tx_id`.

Le mode expérimental ne devient pas le mode de production tout seul. `params.yaml` fixe `alerts.ranking_method: official`. La variable `AML_RANKING_MODE` peut surcharger ce choix, et seulement si elle est définie explicitement.

À la lecture, l'API recalcule `ranking_score` et `ranking_method` selon le mode servi. Une alerte ancienne sans score brut reste lisible : son `ranking_score` retombe alors sur `risk_score`. En mode expérimental, les lignes sans `raw_score` passent après celles qui en ont un.

## 3. Modifications SQLite

`CREATE TABLE IF NOT EXISTS` ne modifie pas une table déjà présente. La migration est donc séparée, dans `src/aml/alerts/db.py` :

1. créer le schéma neuf, avec les trois colonnes, pour une base vide ;
2. lire `PRAGMA table_info(alerts)` ;
3. ajouter `raw_score`, `ranking_score` et `ranking_method` si elles manquent ;
4. recréer la vue `alerts_current` ;
5. créer l'index `(scoring_date, raw_score)` seulement après l'ajout des colonnes.

`risk_score` garde sa contrainte `[0, 1]`. Un score brut n'est jamais écrit dans cette colonne. Un test vérifie qu'écrire `879.94` dans `risk_score` est refusé, et qu'écrire la même valeur dans `raw_score` est accepté.

La base locale du 10 septembre 2022 a été migrée sans perte : 300 alertes, 1 décision et 1 dossier. Les `risk_score` et les statuts sont restés identiques. Les 300 scores bruts manquants ont ensuite été complétés par relecture du champion, sans changer `risk_score`.

## 4. Modifications API

`ModelStore.score_frame` renvoie désormais `risk_score` et `raw_score`. La règle d'alerte isolée reste `risk_score >= seuil`.

Routes de console :

- `GET /v1/console/overview` expose `ranking_method` et `ranking_label` ;
- `GET /v1/console/alerts` trie selon le mode servi et renvoie, pour chaque alerte, `risk_score`, `raw_score`, `ranking_score`, `ranking_method` et `ranking_label` ;
- le détail d'alerte et l'historique de compte suivent le même ordre ;
- le rapport d'investigation distingue le score historique et le score de classement.

`POST /v1/score` conserve `risk_score` et ajoute `raw_score`. Les clients qui lisaient seulement l'ancien champ restent compatibles.

## 5. Modifications frontend

La console affiche :

- `Classement officiel` ou `Classement expérimental` ;
- le score de classement, sans le formater en pourcentage ;
- le score brut avec ses décimales, y compris lorsqu'il dépasse 1 ;
- le score historique, toujours présent.

Le bandeau rappelle que le score de classement ordonne les alertes et n'est pas une probabilité. La jauge qui remplissait la carte jusqu'à 100 % à partir de `risk_score` a été retirée : un score brut élevé n'est plus transformé en `100 %`.

Le graphique « Scores des alertes » trace le score de classement du mode servi. En mode officiel, les têtes de liste restent proches de 1. En mode expérimental, l'axe montre l'échelle du score brut.

## 6. Tests réalisés

Commandes :

- `python -m ruff check src tests scripts`
- `python -m pytest -q`
- `npm run build` dans `web/`

Résultat : ruff sans erreur, 49 tests pytest réussis, compilation TypeScript réussie.

Couverture demandée :

1. extraction du score brut LightGBM, comparée à `predict(..., raw_score=True)` ;
2. persistance d'un `raw_score` hors de `[0, 1]` ;
3. migration d'une base SQLite ancienne, avec conservation de l'alerte existante ;
4. classement décroissant ;
5. départage déterministe par `tx_id` ;
6. conservation du classement officiel par défaut ;
7. empreintes inchangées de `model.joblib`, `preprocessor.joblib` et `threshold.json` ;
8. empreinte inchangée de `reports/metrics.json`, avec K = 300, ROC AUC test 0,9148402970666824 et Recall@K 0,11990950226244344 ;
9. insertion d'une alerte ancienne sans `raw_score` ;
10. cohérence API : le mode officiel et le mode expérimental renvoient le même libellé et le même ordre que le dépôt.

Test spécifique : quatre transactions à `risk_score = 1.0` et scores bruts 41,2 / 120,5 / 37,0 / 88,1. L'ordre officiel suit `tx_id`. L'ordre expérimental suit 120,5 puis 88,1 puis 41,2 puis 37,0. Le même contrôle est rejoué sur la route `/v1/console/alerts`.

Sur le champion réel, le test vérifie aussi qu'il existe au moins deux scores `predict_proba = 1.0` dont les scores bruts diffèrent.

## 7. Résultats vérifiés

Empreintes SHA-256 après la phase, identiques à celles relevées avant modification :

- `artifacts/champion/model.joblib` : `72028d0d32817ce90042ba2268775287bafbbc82e0fed83d58f43b040707dc7f`
- `artifacts/champion/preprocessor.joblib` : `19ef245eb52c07e2cf7fd268cda15dc7970628d1806817eea1170b33a22b9557`
- `artifacts/champion/threshold.json` : `6c0a683eea426bafbf968752769b2221be430985d07a6756538fb58075552888`
- `reports/metrics.json` : `83b2719582ec96c359e529322e34c76930a67ba821ce2288073eb0deff86d486`

Sur la base locale du 10 septembre 2022, après migration et complètement des scores bruts :

- 300 alertes, même ensemble de `tx_id` dans les deux modes ;
- mode servi au repos : `official` ;
- les 24 premières alertes officielles ont toutes `risk_score = 1.0` et suivent `tx_id` ;
- les 8 premières alertes expérimentales ont les scores bruts 879,94 ; 640,05 ; 477,97 ; 443,98 ; 354,97 ; 300,97 ; 296,01 ; 277,47 ;
- `raw_score` observé sur ces 300 alertes : minimum 33,47, maximum 879,94.

Ces chiffres décrivent l'ordre implémenté. Ils ne recalculent pas les métriques officielles et n'utilisent pas les labels de test pour choisir le mode.

L'audit de calibration avait déjà mesuré, sur validation puis sur test, que le score brut améliore la tête de liste à 24, 25 et 50, sans changer le lot des 300. Il avait aussi mesuré que Precision@100 et Precision@200 baissent sur le test. Cette phase n'ajoute pas de nouvelle mesure de labels.

## 8. Limites connues

- Le score brut classe. Il ne mesure pas une probabilité, ni une preuve.
- Le mode expérimental n'est pas le mode servi par défaut.
- Les métriques officielles restent celles du classement par `risk_score`.
- Le gain de tête de liste n'est pas uniforme à tous les rangs : l'audit a montré une baisse de Precision@100 et Precision@200 sur le test.
- Une alerte migrée sans `raw_score` reste classée officiellement. En mode expérimental, elle passe après les alertes qui ont un score brut, jusqu'au complètement.
- Le complètement des scores bruts relit le champion et le jeu de test déjà scorés. Il ne réentraîne pas le modèle.
- La console Streamlit historique continue d'afficher `risk_score`. La console React est l'interface analyste de référence.
- Aucune stratégie multicritère n'est branchée. Elle reste hors de cette phase.

## 9. Activation du mode expérimental

Le service démarre en classement officiel. Pour une démonstration du classement expérimental :

1. laisser le champion, le seuil et K inchangés ;
2. s'assurer que les alertes stockées ont un `raw_score` ;
3. définir `AML_RANKING_MODE=raw_score` dans l'environnement du processus API, ou `alerts.ranking_method: raw_score` dans `params.yaml` ;
4. redémarrer l'API ;
5. vérifier que la console affiche `Classement expérimental` et des scores de classement hors de l'échelle `[0, 1]`.

Pour revenir au mode officiel, retirer la surcharge ou remettre `official`, puis redémarrer l'API.

Ne pas modifier `reports/metrics.json` pour refléter ce mode. Les métriques officielles restent celles du champion et du classement historique.
