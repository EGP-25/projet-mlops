# Phase 4 — Graph Intelligence & Network AML

Date : 2026-12-24

Cette phase enrichit le voisinage d'enquête déjà causal. Elle ne reconstruit pas le graphe, ne change pas LightGBM, et n'introduit aucun nouveau classement officiel.

Une structure de réseau inhabituelle n'est pas une preuve de blanchiment.

## 1. Périmètre conservé

Restent inchangés :

- le champion LightGBM, le préprocesseur et les 50 features ;
- les données, les splits, le seuil officiel et K = 300 ;
- `reports/metrics.json` ;
- le scoring quotidien ;
- le classement officiel et le classement expérimental par score brut ;
- les explications SHAP de la phase 3 ;
- les sessions, rôles et le masquage de la phase 2.

Empreintes relevées avant et après l'implémentation, identiques :

| Fichier | SHA-256 |
| --- | --- |
| `artifacts/champion/model.joblib` | `72028d0d32817ce90042ba2268775287bafbbc82e0fed83d58f43b040707dc7f` |
| `artifacts/champion/preprocessor.joblib` | `19ef245eb52c07e2cf7fd268cda15dc7970628d1806817eea1170b33a22b9557` |
| `artifacts/champion/threshold.json` | `6c0a683eea426bafbf968752769b2221be430985d07a6756538fb58075552888` |
| `artifacts/champion/feature_schema.json` | `4ae73e73db344a732343ea12e9d643a95abd7c713ce5454effc2f376e1f1b254` |
| `reports/metrics.json` | `83b2719582ec96c359e529322e34c76930a67ba821ce2288073eb0deff86d486` |

Métriques officielles inchangées : ROC AUC `0.9148402970666824`, `recall_at_k` `0.11990950226244344`, K = 300, seuil `0.9999999999994671`. Mode servi : `official`.

Aucune dépendance n'a été ajoutée. NetworkX 3.6.1 était déjà présent. Neo4j, Kafka et LLM externe ne sont pas utilisés.

## 2. Ce qui a été ajouté

Le voisinage NetworkX existant est conservé. Il est enrichi :

- arêtes datées, avec jusqu'à 8 transactions justificatives ;
- cycles reconstruits à partir de virements réels, dans l'ordre du temps ;
- exclusion des self-transfers dans la recherche de cycles ;
- nettoyage des horodatages manquants, montants négatifs et `tx_id` dupliqués.

`GET /v1/console/alerts/{alert_id}/graph` reste disponible. Il journalise désormais `view_graph`.

Nouvelle route :

`GET /v1/console/alerts/{alert_id}/network?lookback=6h|24h|72h`

`T` vient uniquement de l'horodatage de l'alerte. Le client ne peut pas fournir un instant postérieur. La fenêtre d'enquête est `[T - lookback, T]`, borne haute incluse. L'historique SHAP de phase 3 reste strictement antérieur à `T`.

La route :

- vérifie le rôle `analyst` ou `supervisor` avant de lire l'alerte ;
- refuse l'administrateur avec 403 ;
- journalise `view_network` ;
- n'expose ni `label` ni les circuits IBM.

Il n'y a pas de route `/network/full`, ni de graphe de compte sans `alert_id`.

## 3. Analyses locales

Toutes les analyses portent sur le voisinage plafonné : 2 sauts, 24 comptes, 40 liens. Aucun graphe global n'est construit dans la console.

| Analyse | Règle |
| --- | --- |
| Cycles | `nx.simple_cycles` de longueur au plus 3, puis reconstruction temporelle. Toutes les rotations sont essayées. |
| Communautés | Louvain, graine 42, sur la version non dirigée et pondérée du voisinage local. |
| Centralités | degré, betweenness, PageRank, uniquement sur ce voisinage. |
| Flux | montants reçus et envoyés, concentration, délai médian réception → sortie. |
| Fan-in / fan-out | au moins 3 contreparties distinctes. |
| Layering | chemin d'au moins 3 comptes, dates non décroissantes. |
| Circular flow | cycle temporellement cohérent. |
| Rapid movement | réception puis sortie d'au moins 50 % du montant, en au plus 24 h. |

Chaque pattern renvoie les comptes, `tx_id`, horodatages et montants qui justifient sa détection.

`network_score_experimental` est une somme plafonnée à 100 de critères binaires. Il est distinct de `risk_score` et de `raw_score`. Il n'est pas une probabilité. Il ne modifie pas le classement officiel. L'interface affiche la méthode et les points de chaque critère.

Les seuils d'enquête sont dans `params.yaml`, section `investigation`. Ils ne changent ni le seuil LightGBM ni K.

## 4. Cache et permissions

Le voisinage et l'analyse réseau sont mis en cache par chemin du parquet, `tx_id`, fenêtre, instant `T` et classe d'accès d'enquête. Le cache n'est servi qu'après le contrôle de rôle. Un changement de fenêtre produit une autre entrée.

Les consultations réseau de l'alerte 301 ont bien écrit `view_network` / `success` dans le journal d'audit.

## 5. Interface

`GraphView` reste un SVG sans nouvelle bibliothèque. L'épaisseur des liens suit le montant. Un clic sur un compte ou un lien affiche les flux, la centralité locale, la communauté et les transactions. Un self-transfer est signalé comme ignoré dans les cycles.

Le panneau d'alerte conserve les blocs SHAP de phase 3. Il ajoute le sélecteur `6h` / `24h` / `72h`, les cycles documentés, les communautés, les centralités, les flux, les patterns et l'indicateur expérimental.

## 6. Vérifications particulières

| Cas | Résultat observé |
| --- | --- |
| Self-transfers | présents dans le voisinage de l'alerte 301, exclus des cycles |
| Cycle temporel | un cycle A-B-C dont les dates se suivent est reconstruit, y compris si NetworkX commence par un autre compte |
| Dates inversées | un cycle de comptes dont les virements reculent dans le temps est écarté |
| Transactions dupliquées | un `tx_id` répété est ramené à une seule ligne |
| Horodatage manquant | la ligne est écartée avant construction du graphe |
| Montant négatif | écarté ; un montant nul reste accepté |
| Transaction postérieure à T | absente du voisinage et de l'analyse réseau |

## 7. Mesures sur l'alerte 301

Alerte 301, transaction `4871815`, instant `2022-09-10 00:04:00`.

| Mesure | Résultat |
| --- | --- |
| Analyse réseau 72 h, premier appel dans le processus | 6,906 s |
| Même appel ensuite, cache | 0,205 s |
| Voisinage seul, premier appel | 3,579 s |
| Premier appel HTTP 72 h depuis la console | 12 141 ms |
| Appel HTTP 6 h | 1 000 ms |
| Voisinage 72 h | 24 comptes, 31 liens, tronqué |
| Cycles temporels 72 h | 0 |
| Communautés locales 72 h | 2 |
| Patterns 72 h | 8, `rapid-movement` et `layering` |
| Indicateur expérimental 72 h | 55 / 100 |
| Transactions locales 72 h | 170 |
| Borne 72 h | `2022-09-07 00:04:00` → `2022-09-10 00:04:00` |
| Voisinage 6 h | 24 comptes, 24 liens, tronqué |
| Indicateur expérimental 6 h | 45 / 100 |
| Transactions locales 6 h | 50 |
| Borne 6 h | `2022-09-09 18:04:00` → `2022-09-10 00:04:00` |

Détail de l'indicateur 72 h : cycle 0/25, fan 0/20, rapid movement 20/20, layering 15/15, betweenness 10/10, communauté 10/10.

Aucune transaction `ts > T` n'est apparue dans les transferts renvoyés.

Le premier calcul 72 h reste au-dessus de 2 s, car la fenêtre contient encore un grand volume avant le plafond local. Le cache ramène l'appel suivant sous 0,3 s dans le processus.

## 8. Tests exécutés

- `python -m ruff check src tests scripts` : aucune erreur ;
- `python -m pytest -q` : 93 tests, succès ;
- `npm run build` dans `web/` : succès ;
- tests unitaires réseau : construction, direction, cycles temporels, self-transfers, communautés, centralités, flux, patterns, graphe vide, compte isolé, doublons, montants, horodatages manquants, exclusion du futur, cache par fenêtre ;
- tests API : 401, 403 administrateur, accès analyste et superviseur, lookback invalide, contrat `/graph`, audit `view_graph` et `view_network` ;
- console : alerte 301 ouverte, SHAP toujours présent, clic sur le virement signalé, clic sur un self-transfer, passage de 72 h à 6 h.

## 9. Limites restantes

- Le voisinage de l'alerte 301 reste tronqué à 24 comptes. Les centralités et communautés décrivent ce voisinage, pas le réseau global.
- L'alerte 301 n'a pas de cycle temporel court impliquant l'émetteur ou le bénéficiaire dans les fenêtres mesurées.
- Le premier calcul 72 h peut dépasser 6 s sur ce poste.
- Les self-transfers restent visibles comme liens. Ils ne créent pas de cycle.
- L'indicateur réseau est expérimental. Il n'entre pas dans le scoring quotidien.
- Les labels et circuits IBM restent réservés à l'évaluation hors console.

La phase 5 n'est pas commencée.
