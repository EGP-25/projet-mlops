# Politique de réentraînement

On ne réentraîne pas à chaque alerte isolée : un jour de dérive produit seulement un `warning`.

`retrain_recommended` apparaît si la part de variables en dérive reste au-dessus de `monitoring.drift_share_threshold` pendant `monitoring.consecutive_days` jours, ou si le rappel différé baisse de plus de `monitoring.recall_drop_rel`.

Le flux quotidien crée alors seulement une recommandation. `retrain_flow` relance `dvc repro`, une recherche courte, puis `promote.py`. Si la promotion échoue, l'ancien alias `champion` reste en place.

La validation appartient à l'équipe. Le retour arrière se fait avec `python scripts/rollback.py <version>`, qui repositionne l'alias `champion` et remet en service l'export archivé. L'API doit ensuite être redémarrée.
