# Phase 4 — Graph Intelligence & Network AML

Date de l'audit : 2026-12-24

Ce document décrit l'existant, les écarts et l'architecture proposée. **Aucun fichier source n'a été modifié pendant l'audit.** L'implémentation ne commencera qu'après approbation.

Une structure de réseau inhabituelle n'est pas une preuve de blanchiment.

## 1. Périmètre conservé

Restent inchangés :

- le champion LightGBM, le préprocesseur et les 50 features ;
- les données d'entraînement, les splits, le seuil officiel et K = 300 ;
- `reports/metrics.json` ;
- le scoring quotidien ;
- le classement officiel et le classement expérimental ;
- les explications SHAP de la phase 3 ;
- l'authentification, les rôles et le masquage de la phase 2 ;
- l'architecture React + FastAPI + SQLite.

Empreintes relevées pendant l'audit, identiques aux phases précédentes :

| Fichier | SHA-256 |
| --- | --- |
| `artifacts/champion/model.joblib` | `72028d0d32817ce90042ba2268775287bafbbc82e0fed83d58f43b040707dc7f` |
| `artifacts/champion/preprocessor.joblib` | `19ef245eb52c07e2cf7fd268cda15dc7970628d1806817eea1170b33a22b9557` |
| `artifacts/champion/threshold.json` | `6c0a683eea426bafbf968752769b2221be430985d07a6756538fb58075552888` |
| `artifacts/champion/feature_schema.json` | `4ae73e73db344a732343ea12e9d643a95abd7c713ce5454effc2f376e1f1b254` |
| `reports/metrics.json` | `83b2719582ec96c359e529322e34c76930a67ba821ce2288073eb0deff86d486` |

Mode de classement servi : `official`.

NetworkX 3.6.1 est déjà installé. Neo4j et Kafka ne sont pas nécessaires.

## 2. Audit du graphe existant

### Modules

| Module | Rôle actuel |
| --- | --- |
| `src/aml/features/graph.py` | Features de graphe du modèle, calculées par jour |
| `src/aml/explain/neighborhood.py` | Voisinage d'enquête d'une alerte |
| `web/src/GraphView.tsx` | Dessin SVG du voisinage |
| `src/aml/data/circuits.py` | Association des motifs IBM, **évaluation seulement** |

`params.yaml` fixe `features.graph_mode = adjacency`, `graph_window = 72h`, `cycle_max_len = 3`. L'enquête utilise `hop_limit = 2`, `max_nodes = 24`, `max_edges = 40`, `max_cycles = 8`.

### Features de graphe du modèle

Pour le jour D, le graphe est construit uniquement sur `[D - 72 h, D[`. Les transactions du jour D, y compris celles antérieures à l'heure du virement, n'entrent pas dans ces features. Les colonnes produites sont les degrés, les flux, l'appartenance à un cycle, le nombre de cycles et `pair_seen_before`. Ces features alimentent LightGBM. **La phase 4 ne doit pas les recalculer ni les modifier.**

### Voisinage d'enquête

`GET /v1/console/alerts/{alert_id}/graph` lit `data/interim/transactions.parquet`.

Construction actuelle :

- nœuds : comptes ;
- arêtes : paires `(src_account, dst_account)` agrégées ;
- fenêtre : `[T - 72 h, T]`, borne haute **incluse** ;
- expansion : 2 sauts depuis l'émetteur et le bénéficiaire ;
- troncature : 24 comptes, en gardant les voisins directs au plus fort montant ;
- arêtes : au plus 40, l'arête de l'alerte d'abord ;
- cycles : `nx.simple_cycles(..., length_bound=3)`, seulement s'ils contiennent l'émetteur ou le bénéficiaire.

Chaque arête expose `n_transfers`, `amount_paid` total et jusqu'à 3 `tx_id`. Les dates individuelles ne sont pas renvoyées.

### Visualisation

`GraphView` place l'émetteur à gauche, le bénéficiaire à droite, les autres comptes en deux rangées. La direction est une flèche. Un compte de cycle a un contour plus marqué. Le survol affiche l'identifiant complet. Il n'y a pas de clic, pas d'épaisseur selon le montant, pas de détail de transaction. La liste sous le dessin ne montre que 8 liens.

### Ce qui n'existe pas encore

- détail d'un cycle : transactions, montants, durée, dates, montant initial et montant retourné ;
- communautés ;
- centralités d'enquête (`degree`, `betweenness`, PageRank) ;
- analyse de flux d'enquête au-delà de l'historique de phase 3 ;
- détecteurs fan-in, fan-out, layering, circular flow, rapid movement, avec transactions justificatives ;
- indicateur réseau expérimental distinct de LightGBM ;
- filtres temporels réglables dans l'interface.

Les cycles courts du voisinage existent déjà. La phase 4 doit les enrichir, pas les réécrire comme s'ils étaient absents.

## 3. Audit des données

Fichier d'enquête : `data/interim/transactions.parquet`, 164,27 Mo, **5 077 237** lignes.

| Colonne | Usage graphe |
| --- | --- |
| `tx_id` | identifiant unique, 0 doublon |
| `ts` | horodatage, min `2022-09-01 00:00:00`, max `2022-09-10 23:59:00`, 0 valeur manquante |
| `src_account` / `dst_account` | 496 969 émetteurs, 420 621 bénéficiaires, 515 070 comptes distincts |
| `amount_paid` | montant du flux, min `1e-06`, max `1.046e12`, 0 nul, 0 négatif |
| `amount_received` | montant reçu, 0 nul, 0 négatif |
| `payment_format` | Cheque, Credit Card, ACH, Cash, Reinvestment, Wire, Bitcoin |
| `src_bank` / `dst_bank` | banques |
| `currency_paid` / `currency_received` | devises |
| `label` | présent dans le fichier, **interdit** comme conclusion d'enquête |

Il y a 590 819 virements où `src_account = dst_account`. Un cycle doit ignorer ces boucles sur un seul compte, comme le fait déjà le mode `adjacency` des features.

`data/interim/circuits.parquet` contient 3 209 lignes de motifs IBM (`FAN-IN`, `FAN-OUT`, `CYCLE`, `GATHER-SCATTER`, etc.). Ces motifs servent à l'évaluation `circuit_recall_at_k`. Ils ne doivent pas être joints à l'écran d'enquête comme vérité.

### Mesures de performance réelles

| Mesure | Résultat |
| --- | --- |
| Lecture des colonnes utiles de tout le parquet | 0,481 s, 5 077 237 lignes |
| Filtre du jour `2022-09-10` | 0,062 s, 208 325 lignes |
| Filtre 72 h autour de l'alerte 301 | 0,171 s, 1 619 985 lignes |
| Comptes distincts dans cette fenêtre 72 h | 360 936 |
| `neighborhood_for_tx(4871815)` à froid | 1,721 s |
| Même appel ensuite | 1,086 s |
| Voisinage renvoyé pour l'alerte 301 | 24 nœuds, 31 liens, 0 cycle, tronqué |
| Expansion brute à 1 saut | 5 comptes, 19 virements touchés |
| Expansion brute à 2 sauts | **932 comptes**, 4 999 virements touchés |

Le cache actuel mémorise la fenêtre temporelle, pas le sous-graphe. Relire 1,6 million de lignes puis explorer 932 comptes explique pourquoi l'appel « warm » reste autour d'une seconde.

Conséquence : les analyses de phase 4 doivent rester sur le **voisinage plafonné**, pas sur le graphe global ni sur les 360 936 comptes de la fenêtre.

Betweenness et Louvain sont calculables sur 24 nœuds. Ils ne le sont pas, dans une requête interactive, sur la fenêtre entière.

Le schéma Pandera accepte `amount_paid >= 0`. Les tests de phase 4 devront tout de même couvrir montants nuls ou négatifs, horodatages manquants, graphe vide et compte isolé, même si le fichier actuel n'en contient pas.

## 4. Audit de l'interface

La console React existante contient :

- tableau de bord : scores, file d'alertes, KPI ;
- file d'alertes et panneau de détail ;
- phase 3 : faits, SHAP, historique strictement antérieur ;
- voisinage `GraphView` ;
- page Comptes : liste des émetteurs déjà alertés et de leurs alertes, sans graphe ni borne `T` ;
- dossiers, dérive, modèle, administration.

Sous 1100 px, la même console reste affichée après connexion. Il n'y a pas de seconde application à créer.

La page Comptes ne doit pas ouvrir un graphe « jusqu'à maintenant ». Toute vue réseau d'un compte devra être rattachée à une alerte, donc à un instant `T`.

## 5. Audit de sécurité

Présent :

- cookie `aml_session` HttpOnly, SameSite=Lax ;
- rôles `analyst`, `supervisor`, `admin` ;
- `X-API-Key` pour le service ;
- `_require_investigation` avant lecture d'alerte, graphe, explication, rapport ;
- administrateur refusé sur les routes d'enquête ;
- masquage des comptes dans les listes ;
- identifiants complets seulement dans le détail déjà autorisé ;
- journal d'audit en ajout seul.

Écarts constatés, à traiter pendant l'implémentation sans affaiblir le reste :

- `GET /alerts/{alert_id}/graph` ne journalise pas encore `view_graph` ;
- le graphe renvoie les identifiants complets, comme le détail d'alerte ; les nouvelles routes devront suivre la même règle, et les listes rester masquées ;
- la page Comptes n'offre pas de contexte réseau, donc pas encore de contrôle temporel sur une telle vue.

Les nouvelles routes devront :

- exiger `analyst` ou `supervisor` **avant** de charger l'alerte ou les transactions ;
- journaliser l'investigation réseau ;
- ne jamais accepter un horodatage client qui dépasserait `T` de l'alerte ;
- ne pas exposer `label` ni les circuits IBM.

## 6. Fonctionnalités déjà disponibles

1. Features de graphe causales du modèle, jours précédents seulement.
2. Voisinage d'alerte NetworkX, fenêtre 72 h jusqu'à `T`.
3. Cycles courts d'enquête, longueur maximale 3, plafonnés.
4. Visualisation SVG directionnelle, avec indicateur de cycle.
5. Historique de compte de phase 3, strictement avant `T`.
6. Permissions et masquage de phase 2.
7. SHAP et scores `risk_score` / `raw_score`.

## 7. Fonctionnalités manquantes

1. Visualisation interactive : clic, montant visuel, détail compte/transaction.
2. Cycles documentés par transactions, durée et montants aller/retour.
3. Communautés locales.
4. Centralités d'enquête.
5. Analyse de flux d'enquête, y compris délai réception → redistribution.
6. Patterns fan-in, fan-out, layering, circular flow, rapid movement, avec justificatifs.
7. Indicateur réseau expérimental, séparé du score LightGBM.
8. Filtres temporels d'enquête, bornés par `T`.
9. Journal d'audit de la consultation réseau.

## 8. Problèmes identifiés

1. **Fuite si l'on élargit mal la fenêtre.** Le voisinage actuel inclut `T`. L'historique SHAP exclut `T`. Les deux bornes doivent rester distinctes et documentées.
2. **Explosion à 2 sauts.** 932 comptes pour l'alerte 301 avant plafond. Sans plafond, React et NetworkX deviennent inutilisables.
3. **DiGraph agrégé.** Plusieurs virements entre deux comptes deviennent une seule arête. Un cycle de comptes n'est un cycle temporel que si les dates des virements se suivent.
4. **Cycles de comptes ≠ cycles de fonds.** Il faut reconstruire les transactions et vérifier l'ordre temporel.
5. **Self-transfers.** 590 819 lignes. Elles ne doivent pas créer de faux cycles.
6. **GraphView non interactif.** Le montant n'est pas visuel. Le clic n'ouvre aucun détail.
7. **Page Comptes sans `T`.** Un graphe de compte non borné lirait des virements postérieurs à l'alerte examinée.
8. **Pas d'audit `view_graph`.**
9. **Latence déjà proche de 1 à 2 s** pour le voisinage actuel. Ajouter des analyses globales aggraverait ce coût.
10. **`label` et circuits IBM** sont dans les fichiers. Les utiliser à l'écran transformerait l'enquête en lecture de la réponse.

## 9. Architecture proposée

Principe : enrichir le voisinage d'alerte déjà causal. Pas de graphe global. Pas de nouveau score officiel.

Deux familles d'analyses, jamais mélangées :

| Famille | Borne | Usage |
| --- | --- | --- |
| Investigation à l'instant `T` | transactions avec `T - lookback <= ts <= T` | console, alerte, graphe, patterns, indicateur expérimental |
| Historique de compte | `ts < T`, déjà en phase 3 | contexte SHAP, flux antérieurs |
| Ensemble des données disponibles | tout le parquet | **hors console d'alerte** ; interdit pour une investigation à `T` |

La borne haute inclusive `ts <= T` reste celle du voisinage actuel, car le virement alerté fait partie de la structure observée à `T`. Aucune transaction `ts > T` n'est lue.

Un filtre d'interface pourra seulement **resserrer** la fenêtre, par exemple 6 h, 24 h ou 72 h, jamais l'étendre au-delà de `T`.

### A. Visualisation

Enrichir `GraphView` :

- nœuds = comptes, arêtes = flux agrégés déjà calculés ;
- épaisseur de l'arête proportionnelle au montant, avec plafond visuel ;
- taille ou teinte du nœud selon un indicateur **explicable et local** : rôle, appartenance à un cycle documenté, flux total, centralité locale ;
- clic sur un nœud : identifiant, flux, centralité, patterns ;
- clic sur une arête : nombre de virements, montant, `tx_id`, dates si elles sont renvoyées.

Pas de bibliothèque de graphe supplémentaire. Le SVG actuel suffit si le plafond de 24 nœuds est conservé.

### B. Cycles

Conserver `nx.simple_cycles` avec `cycle_max_len = 3` par défaut, éventuellement 4 si les mesures restent sous le budget.

Pour chaque cycle de comptes, reconstruire les virements de la fenêtre sur chaque arc, puis :

- garder le cycle seulement s'il existe une suite de transactions dont les horodatages sont non décroissants ;
- publier comptes, `tx_id`, montants, dates, durée, montant du premier arc et montant de l'arc de retour ;
- ignorer les self-transfers ;
- plafonner le nombre de cycles comme aujourd'hui.

Un cycle n'est pas étiqueté suspect. Le texte dira « cycle observé ».

### C. Communautés

Algorithme proposé : `networkx.community.louvain_communities`, déjà présent dans NetworkX 3.6.1, appliqué à la version **non dirigée** et pondérée par le montant du voisinage local.

Pourquoi Louvain plutôt que greedy modularity : le graphe d'enquête est petit, Louvain est disponible sans nouvelle dépendance, et le résultat est déterministe si `seed=42`.

Pour chaque communauté :

- taille ;
- comptes ;
- volume et nombre de transactions internes ;
- comptes centraux de la communauté, selon le degré pondéré local.

Une communauté est un groupe fortement connecté dans **ce** voisinage, pas une organisation.

Si le voisinage a moins de 3 comptes, renvoyer une seule communauté ou aucune, sans erreur.

### D. Centralités

Sur le DiGraph local uniquement :

- `degree_centrality` : connexions ;
- `betweenness_centrality` : comptes intermédiaires ;
- `pagerank` : comptes recevant des flux depuis d'autres comptes déjà centraux.

Ces scores décrivent la place dans le voisinage affiché. Ils ne sont pas comparables d'une alerte à l'autre sans rappeler la troncature. Une centralité élevée n'est pas un indice de blanchiment.

Betweenness sur 24 nœuds est acceptable. Betweenness sur 360 936 comptes ne le serait pas.

### E. Flux

Pour chaque compte du voisinage, dans la fenêtre bornée par `T` :

- montant reçu et montant envoyé ;
- nombre de virements entrants et sortants ;
- nombre de contreparties sources et destinations ;
- écart `in - out` ;
- concentration : part du premier émetteur dans les entrées, part du premier bénéficiaire dans les sorties ;
- délai médian entre une réception et la sortie suivante, si les deux existent.

Les délais utilisent uniquement les transactions de la fenêtre. Un délai n'est calculé que si la sortie est postérieure ou égale à la réception, et toujours `<= T`.

### F. Patterns documentés

Règles proposées, toutes calculées sur la fenêtre `[T - lookback, T]` du voisinage retenu :

| Pattern | Règle | Justificatif |
| --- | --- | --- |
| Fan-in | au moins 3 émetteurs distincts vers le même compte | les virements entrants retenus |
| Fan-out | au moins 3 bénéficiaires distincts depuis le même compte | les virements sortants retenus |
| Layering | chemin dirigé d'au moins 3 comptes, hors self-transfer, avec dates non décroissantes | les transactions du chemin |
| Circular flow | cycle temporellement cohérent au sens de la section B | les transactions du cycle |
| Rapid movement | même compte, réception puis sortie d'au moins 50 % du montant reçu, en au plus 24 h, les deux `<= T` | la paire réception / sortie |

Les seuils 3, 50 % et 24 h sont des paramètres d'enquête, à écrire dans `params.yaml` sous `investigation`. Ils ne changent ni le seuil LightGBM ni K.

Chaque détection renvoie les transactions. Aucune règle n'utilise `label` ni `pattern_type` IBM.

### G. Indicateur réseau expérimental

Nom proposé : `network_score_experimental`.

Il ne remplace pas `risk_score`, ne modifie pas `raw_score`, n'entre pas dans le classement, n'est pas une probabilité, et ne change pas les alertes officielles.

Calcul transparent, sur le voisinage local uniquement, somme plafonnée à 100 :

| Critère | Points max | Calcul |
| --- | --- | --- |
| Cycle temporel impliquant l'émetteur ou le bénéficiaire | 25 | 25 si au moins un, sinon 0 |
| Fan-in ou fan-out sur l'émetteur ou le bénéficiaire | 20 | 20 si au moins un, sinon 0 |
| Rapid movement sur l'émetteur | 20 | 20 si détecté, sinon 0 |
| Layering impliquant l'émetteur ou le bénéficiaire | 15 | 15 si au moins un chemin, sinon 0 |
| Betweenness locale de l'émetteur au-dessus de la médiane du voisinage | 10 | 10 si vrai, sinon 0 |
| Communauté locale d'au moins 4 comptes contenant l'émetteur | 10 | 10 si vrai, sinon 0 |

La réponse API listera chaque critère, les points obtenus et les transactions associées. L'interface l'affichera comme **indicateur expérimental de structure**, à côté des scores LightGBM, jamais à leur place.

## 10. Schéma d'architecture

```mermaid
flowchart LR
  Analyst[Console React] -->|cookie session| API[FastAPI]
  API --> Auth[Roles Phase 2]
  Auth --> Alert[Alerte SQLite]
  Alert --> Bound["Borne T = ts de l'alerte"]
  Bound --> Window["transactions T-lookback a T"]
  Window --> Local[Voisinage NetworkX plafonne]
  Local --> Cycles[Cycles temporels]
  Local --> Comm[Louvain local]
  Local --> Cent[Centralites locales]
  Local --> Flow[Flux et delais]
  Local --> Patterns[Patterns documentes]
  Cycles --> Indicator[network_score_experimental]
  Comm --> Indicator
  Cent --> Indicator
  Flow --> Indicator
  Patterns --> Indicator
  Local --> UI[GraphView enrichi]
  Indicator --> UI
  Alert --> Scores[risk_score et raw_score inchanges]
  Alert --> Shap[SHAP Phase 3]
```

## 11. Fichiers

À modifier seulement après approbation :

- `src/aml/explain/neighborhood.py` : transactions datées, cycles temporels, conservation des plafonds ;
- `src/aml/serving/console.py` : route réseau, audit, contrôle de rôle avant lecture ;
- `src/aml/explain/report.py` : reprise facultative des structures observées ;
- `params.yaml` : seuils d'enquête uniquement ;
- `web/src/api.ts`, `web/src/GraphView.tsx`, `web/src/App.tsx`, `web/src/index.css` ;
- `docs/architecture.md`.

À créer :

- `src/aml/explain/network_intelligence.py` : communautés, centralités, flux, patterns, indicateur ;
- `tests/unit/test_network_intelligence.py` ;
- `tests/api/test_network.py` ;
- `docs/phase4_graph_intelligence.md` en fin d'implémentation.

Inchangés : champion, scoring quotidien, ranking, SHAP, auth.

## 12. Routes API envisagées

Conserver `GET /v1/console/alerts/{alert_id}/graph` pour ne pas casser le contrat actuel.

Ajouter :

`GET /v1/console/alerts/{alert_id}/network`

Paramètres facultatifs :

- `lookback` parmi `6h`, `24h`, `72h`, défaut `72h` ;
- jamais de `as_of` libre : `T` vient de l'alerte.

Réponse prévue :

- `temporal_bound` : `{start, end, end_inclusive: true, future_excluded: true}` ;
- `graph` : nœuds et arêtes enrichis ;
- `cycles` détaillés ;
- `communities` ;
- `centrality` ;
- `flows` ;
- `patterns` ;
- `network_score_experimental` et le détail des critères ;
- `disclaimer`.

La route vérifie le rôle, puis charge l'alerte, puis les transactions. Elle journalise `view_network`.

Pas de route globale `/network/full`. Pas de route compte sans `alert_id`.

## 13. Composants React envisagés

- `GraphView` enrichi : clic, épaisseur, sélection ;
- dans le panneau d'alerte existant, sous le voisinage : cycles, communautés, centralités, flux, patterns, indicateur expérimental ;
- sélecteur de fenêtre `6h` / `24h` / `72h`, borné par `T` ;
- conservation des blocs Phase 3.

Pas de nouvelle page, pas de second frontend.

## 14. Risques de performance

1. Recalculer le voisinage pour `/graph` et `/network` doublerait un appel déjà à 1–2 s. Proposition : cache du voisinage et de l'analyse réseau par `(tx_id, lookback, T)`.
2. Betweenness et Louvain doivent rester sur le graphe plafonné.
3. Reconstruire les transactions d'un cycle exige de garder les lignes de la fenêtre locale, pas seulement les arêtes agrégées.
4. Un filtre 6 h réduit le volume ; 72 h reste le cas le plus lourd.
5. Mesures cibles après implémentation : premier appel réseau d'une alerte, appel en cache, et contrôle qu'aucune ligne `ts > T` n'est lue.

## 15. Tests nécessaires

- construction du graphe et direction des arêtes ;
- cycles de comptes et cycles temporellement cohérents ;
- self-transfer ignoré dans les cycles ;
- communautés, y compris graphe vide et petit voisinage ;
- centralités sur un graphe connu ;
- flux, concentration, délai réception → sortie ;
- chaque pattern et ses transactions justificatives ;
- compte isolé, transactions dupliquées d'arête, montant nul ou négatif, horodatage manquant ;
- exclusion de toute transaction `ts > T` ;
- filtre `lookback` qui ne peut pas dépasser `T` ;
- 401, 403 administrateur, accès analyste et superviseur ;
- compatibilité de `/graph`, SHAP, classement officiel ;
- empreintes champion et métriques ;
- mesure de temps sur l'alerte 301 et sur la fenêtre 72 h réelle.

Aucun de ces tests d'implémentation n'a été exécuté : cette étape s'arrête à l'audit et au plan.

## 16. Décision demandée

L'implémentation proposée :

- n'ajoute ni Neo4j, ni Kafka, ni dépendance ;
- n'utilise le graphe global de 5 millions de lignes dans aucune requête ;
- n'introduit l'indicateur réseau que comme lecture expérimentale ;
- attend l'approbation avant toute modification du code.

La phase 5 ne sera pas commencée.
