# Phase 3 — Explainable AI avancée

Date : 2026-12-24

Cette phase enrichit l'enquête d'une alerte. Elle ne réentraîne pas le modèle, ne recalcule pas les métriques officielles, et ne modifie ni le scoring quotidien ni le classement.

Le champion LightGBM, le préprocesseur, les 50 features, le seuil, K = 300, les jeux, les splits et `reports/metrics.json` sont inchangés.

## Ce qui a été ajouté

Une route d'enquête :

`GET /v1/console/alerts/{alert_id}/explanation`

Elle est réservée aux rôles `analyst` et `supervisor`. L'administrateur reçoit 403. Le contrôle de rôle est fait avant la lecture de l'alerte. La clé de service conserve l'accès console déjà prévu en phase 2.

La réponse sépare trois blocs :

1. **Faits observés** : transaction, horodatage, montant, format, devise, comptes.
2. **Explication du modèle** : les 50 contributions, classées par valeur absolue, avec la valeur réelle de chaque feature, le signe, la valeur de base, la somme et le score brut reconstruit.
3. **Contexte historique** : statistiques du compte émetteur calculées uniquement sur les virements dont l'horodatage est **strictement antérieur** à celui de l'alerte.

Les scores restent distincts :

- `risk_score` : score historique issu de `predict_proba` ;
- `raw_score` : score brut LightGBM, avant la sigmoïde ;
- contributions SHAP : elles expliquent le score brut. Elles n'expliquent pas `risk_score`, ne sont pas une probabilité, et ne constituent pas une preuve de blanchiment.

Le panneau React existant affiche ces trois blocs, des barres positives et négatives, et les valeurs des features. Aucune seconde interface n'a été créée. Aucun LLM externe n'a été ajouté. Aucune donnée n'est envoyée à un service externe. Aucune dépendance n'a été ajoutée.

## Calcul SHAP et cache

Le calcul réutilise le champion déjà exporté et `shap.TreeExplainer`. Le scoring quotidien continue d'enregistrer seulement les trois motifs positifs dans `reasons_json`. Ce format n'a pas changé.

Mesure réelle sur l'alerte 301 (`tx_id` 4871815), API locale du 2026-12-24 :

| Mesure | Valeur |
| --- | --- |
| `risk_score` | 1.0 |
| `raw_score` | 37.862369109017635 |
| valeur de base SHAP | -4438.328388810791 |
| somme des 50 contributions | 4476.1908 |
| score brut reconstruit | 37.8624 |
| contributions positives | 17 |
| contributions négatives | 33 |
| premier calcul SHAP | 21.348 ms, puis 27.299 ms dans la console |
| second appel | servi depuis le cache, sans nouveau calcul |

Le cache mémoire est indexé par répertoire du modèle, version et `tx_id`. Il évite de recalculer SHAP à chaque réouverture de la même alerte dans le même processus.

## Historique causal

L'historique lit `data/interim/transactions.parquet`. Le cutoff est l'horodatage du virement de l'alerte. La condition appliquée est `ts < cutoff`. Les virements au même instant et les virements postérieurs sont exclus. Si le virement de l'alerte est introuvable, l'historique n'est pas reconstruit, afin de ne pas inventer une borne temporelle.

Sur l'alerte 301, 47 virements antérieurs ont été retenus pour le compte émetteur.

## Repli des anciennes alertes

Si la ligne de features ou le champion est indisponible, la route renvoie `model.available = false`, un message explicite, et les motifs déjà stockés. React affiche ce secours. Les 300 alertes existantes restent lisibles.

La première ouverture de l'alerte 301 dans la console, pendant un redémarrage de l'API, a bien montré ce repli : les trois phrases enregistrées sont restées visibles.

## Fichiers

Créés :

- `src/aml/explain/account_context.py`
- `src/aml/explain/alert_explanation.py`
- `tests/unit/test_shap_explanation.py`
- `tests/unit/test_account_context.py`
- `tests/api/test_explanation.py`
- `docs/phase3_explainable_ai.md`

Modifiés :

- `src/aml/explain/shap_explainer.py` : classement complet, valeur de base, méthode SHAP ou repli. `explain_matrix` et `top_reasons` gardent leur comportement pour le scoring.
- `src/aml/serving/console.py` : route d'explication, contrôle de rôle avant lecture.
- `src/aml/explain/report.py` : le rapport reprend scores, explication et historique, ou le repli.
- `src/aml/alerts/db.py` : la recréation de la vue `alerts_current` utilise `CREATE VIEW IF NOT EXISTS` après `DROP VIEW IF EXISTS`, pour que l'ouverture simultanée du détail, du graphe et de l'explication ne provoque plus `view alerts_current already exists`.
- `web/src/api.ts`, `web/src/App.tsx`, `web/src/index.css`
- `docs/architecture.md`

Non modifiés : champion, préprocesseur, schéma des 50 features, seuil, datasets, splits, `reports/metrics.json`, scoring quotidien, règle d'alerte, classement officiel et classement expérimental.

## Tests réellement exécutés

Commandes :

```text
python -m ruff check src tests scripts
python -m pytest -q
cd web && npm run build
```

Résultat final : ruff OK, **74 tests réussis**, build React OK.

Les nouveaux tests couvrent :

- contributions positives et négatives, feature manquante, longueur incohérente ;
- additivité SHAP sur un mini-modèle, puis sur le champion ;
- ordre des 50 features identique au schéma, au préprocesseur et à `all_feature_names()` ;
- historique sans virement de même instant ni virement futur ;
- 401 sans session, 403 administrateur, accès superviseur ;
- repli d'une ancienne alerte sans recalcul possible ;
- reconstruction du score brut et cache sur le champion local ;
- classement officiel toujours par défaut.

Vérifications manuelles réellement faites :

- alerte 301 ouverte dans React : faits, 50 contributions, historique strict, voisinage et rapport ;
- appel concurrent détail + graphe + explication : quatre réponses 200 après le correctif de vue SQLite ;
- administrateur : 403 sur `/explanation` ;
- empreintes SHA-256 avant et après identiques.

## Empreintes

| Fichier | SHA-256 |
| --- | --- |
| `artifacts/champion/model.joblib` | `72028d0d32817ce90042ba2268775287bafbbc82e0fed83d58f43b040707dc7f` |
| `artifacts/champion/preprocessor.joblib` | `19ef245eb52c07e2cf7fd268cda15dc7970628d1806817eea1170b33a22b9557` |
| `artifacts/champion/threshold.json` | `6c0a683eea426bafbf968752769b2221be430985d07a6756538fb58075552888` |
| `artifacts/champion/feature_schema.json` | `4ae73e73db344a732343ea12e9d643a95abd7c713ce5454effc2f376e1f1b254` |
| `reports/metrics.json` | `83b2719582ec96c359e529322e34c76930a67ba821ce2288073eb0deff86d486` |

Métriques officielles inchangées : ROC AUC test `0.9148402970666824`, recall@K `0.11990950226244344`, K = 300, seuil `0.9999999999994671`. Mode servi : `official`.

Les protections de la phase 2 restent en place : session, rôles, masquage des listes, journal d'audit en ajout seul. `tests/api/test_security.py` a été rejoué avec le reste de la suite.

## Limites restantes

- Une contribution SHAP décrit le modèle. Elle n'établit ni une cause, ni un blanchiment.
- `risk_score` saturé à 1.0 n'est pas une probabilité calibrée.
- Les valeurs SHAP, par exemple 5928 pour `payment_format`, se lisent sur l'échelle du score brut.
- Le scoring quotidien continue de stocker seulement trois motifs positifs. Le détail complet est recalculé à l'ouverture, puis mis en cache processus.
- Si SHAP échoue, le repli importance × écart à la médiane reste disponible. Il est alors étiqueté `fallback`, et n'est pas une valeur SHAP.
- `check_additivity` reste désactivé, comme avant. La reconstruction base + somme a toutefois été vérifiée contre le score brut.
- Le voisinage d'enquête inclut encore les virements jusqu'à l'instant de l'alerte. L'historique de phase 3, lui, s'arrête strictement avant cet instant.
- Le cache d'explication est local au processus. Un redémarrage de l'API le vide.
- Le cookie de session reste `Secure=False`, adapté au HTTP local. Il n'y a toujours pas de jeton CSRF dédié.
- Le jeu est synthétique. Cette phase n'ajoute aucune conformité juridique.

La phase 4 n'a pas été commencée.
