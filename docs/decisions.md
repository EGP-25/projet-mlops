# Journal des décisions

| Date | Choix | Raison |
|---|---|---|
| 2026-12-22 | `end_date = 2022-09-10` | L'audit montre une queue quasi uniquement positive après cette date. |
| 2026-12-22 | `budget_per_day = 300` | Les jours retenus ont au moins 322 positifs ; K=300 garde un plafond de rappel utile pour trois analystes. |
| 2026-12-22 | fenêtres `6h`, `24h`, `72h` | Horodatage à la minute : une fenêtre d'une heure serait souvent vide. |
| 2026-12-22 | `graph_mode = adjacency` | Banc sur 250 000 lignes : `adjacency` 0,25 s et `networkx` 0,20 s. Le mode adjacency est conservé pour le calcul des cycles. |
| 2026-12-22 | candidat promu en bootstrap | `recall_at_k` valid = 0,1633 et test = 0,1199, au-dessus des gates de `baseline_v0`. |
| 2026-12-22 | `automl.time_budget_s = 120` | Écart local par rapport aux 600 s de la spécification, pour rester utilisable sur ce poste. |
| 2026-12-22 | gates fixés au niveau de `baseline_v0` | valid 0,0056 et test 0,0136, mesurés après ingest. Un candidat doit au moins égaler la référence. |
| 2026-12-22 | source Hugging Face | Pas d'identifiants Kaggle sur le poste ; empreintes SHA-256 conservées. |
| 2026-12-24 | arbitrage sur le 2022-09-09 | Jour absent du train, de la validation et du test. Règle fixée avant le calcul : `recall_at_k` et `pr_auc` supérieurs. |
| 2026-12-24 | XGBoost promu en version 2 | Arbitrage : `recall_at_k` 0,2043 contre 0,0525, `pr_auc` 0,1971 contre 0,0199. Test lu une fois, après le choix : `recall_at_k` 0,4434. |
