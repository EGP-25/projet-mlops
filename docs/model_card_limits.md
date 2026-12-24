## Limites
Labels issus d'un générateur synthétique. Une alerte est un signal à vérifier, pas une preuve d'irrégularité. Un score mesuré sur HI-Small ne prouve pas une performance en banque réelle.
Les alertes de la version 2 portent presque toutes sur les virements ACH : le rappel est nul sur les autres formats du jour de test. Les résultats varient aussi beaucoup d'un jour à l'autre (`docs/model_v2_xgboost.md`).

## Ce qui resterait à valider sur des données réelles
- Les labels : ici ils viennent du générateur. En réel, il faudrait des dossiers déjà revus par une cellule de conformité, avec le délai réel avant confirmation.
- La qualité des virements : valeurs manquantes, corrections, doublons, retards d'horodatage, et comptes qui changent d'identifiant.
- Les variables : vérifier que les agrégats par compte et par fenêtre, ainsi que les motifs de circuits, séparent encore le risque hors du générateur.
- Le seuil et K = 300 : les recalibrer sur le volume réel et sur la capacité réelle des analystes.
- La stabilité : mesurer la dérive sur plusieurs mois, pas seulement sur la période courte de HI-Small.
- Les écarts entre groupes : les reprendre sur des groupes opérationnels réels, avec un effectif suffisant.
- L'usage : mesurer le taux de faux positifs, l'accord entre analystes, et le fait qu'aucune décision automatique n'est prise.
- Le cadre : base légale, durée de conservation, droits d'accès, et scoring d'un virement brut via un historique de compte réel.

## Revue humaine
Obligatoire. Toute décision est enregistrée dans le journal `decisions`.
