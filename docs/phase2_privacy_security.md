# Phase 2 — Privacy by Design, sécurité et protection des données

Date : 2026-12-24

Ce document décrit les mesures ajoutées à la plateforme AML. Le jeu actuel est **synthétique** (IBM AML HI-Small). Ces mesures préparent un usage plus prudent. Elles **ne rendent pas** le projet conforme à la loi marocaine 09-08. Une conformité réelle exigerait un traitement de données réelles, une analyse juridique, et les formalités applicables auprès de la CNDP.

Le champion LightGBM, le préprocesseur, le seuil, K = 300, les métriques officielles et le classement officiel par défaut n'ont pas été modifiés.

## Architecture de sécurité

```mermaid
flowchart LR
  Browser[Console React] -->|cookie HttpOnly aml_session| Proxy[Vite ou serve.mjs]
  Proxy -->|sans clé API injectée| API[FastAPI]
  Service[Automate] -->|X-API-Key| API
  API --> Auth[Sessions et rôles]
  Auth --> RBAC[Contrôle backend]
  RBAC --> Console[Routes /v1/console]
  RBAC --> Admin[Routes /v1/admin]
  Console --> Mask[Masquage des listes]
  Console --> Cases[Dossiers autorisés]
  Auth --> Audit[(audit_log ajout seul)]
  Console --> DB[(SQLite)]
  Admin --> DB
  API --> Model[Champion LightGBM inchangé]
```

Deux modes d'accès coexistent :

- la console humaine s'authentifie par identifiant et mot de passe, puis par cookie de session ;
- les automates et les tests conservent `X-API-Key`, comparée en temps constant.

Le proxy de développement n'injecte plus la clé d'API dans le navigateur.

## Modèle de gestion des rôles

| Rôle | Droits |
| --- | --- |
| Analyste | Alertes autorisées, SHAP, transactions, création et consultation de ses dossiers |
| Superviseur | Consultation des dossiers, examen des décisions, supervision des investigations |
| Administrateur | Utilisateurs, rôles, journaux d'audit, paramètres de session |
| Service (`X-API-Key`) | Accès automate déjà utilisé par le scoring et les tests, sans session humaine |

Le moindre privilège est appliqué côté FastAPI. Un administrateur ne lit pas les alertes. Un analyste ne lit pas le dossier d'un autre analyste. L'identité d'une session prime sur tout `analyst_id` envoyé par le client.

Comptes de démonstration locale, créés seulement si `AML_DEMO_USERS=1` :

- `analyste-demo` / `aml-demo`
- `superviseur-demo` / `aml-super`
- `admin-demo` / `aml-admin1`

Ces valeurs ne sont pas des secrets de production. Elles ne doivent pas être réutilisées hors démonstration.

## Classification des données

| Catégorie | Exemples dans ce projet | Nature actuelle |
| --- | --- | --- |
| Identifiants de comptes | `account_id`, nœuds du graphe | Identifiants synthétiques du générateur IBM |
| Identifiants de clients | Non fournis par HI-Small | Absents |
| Bénéficiaires | Compte destinataire dans le voisinage | Identifiant de compte synthétique |
| Données transactionnelles | Montant, format, horodatage, score | Données d'analyse |
| Notes d'investigation | Commentaires, événements de dossier | Peuvent devenir personnelles si un opérateur y écrit un nom réel |
| Identité opérateur | `username`, rôle | Donnée professionnelle de l'utilisateur de la console |

Les données bancaires ne sont pas, à elles seules, la catégorie juridique stricte des **données sensibles** au sens de la loi 09-08. Cette catégorie vise notamment l'origine raciale, les opinions, la santé, ou d'autres données expressément listées. Un virement reste en principe une donnée à caractère personnel dès lors qu'il se rattache à une personne identifiable. Cette distinction devra être confirmée par un conseil juridique avant tout jeu réel.

## Pseudonymisation et masquage

**Pseudonymisation** : remplacer un identifiant par un alias réversible, conservé avec une table de correspondance. Ce projet ne crée pas encore cette table. Les identifiants restent en base pour l'analyse de graphe.

**Anonymisation** : rendre impossible, de façon irréversible, le rattachement à une personne. Le masquage d'affichage n'est **pas** une anonymisation.

Mesures en place :

- les listes d'alertes et de comptes exposent `account_masked` (`••••` + 4 derniers caractères) ;
- l'interface affiche l'identifiant masqué dans les files ;
- le détail d'une alerte, ouvert par un utilisateur autorisé, conserve l'identifiant complet nécessaire à l'enquête et au graphe ;
- les titres de dossiers générés automatiquement utilisent l'identifiant masqué ;
- les journaux d'audit enregistrent l'identifiant d'alerte ou de dossier, pas le numéro de compte complet.

## Journalisation

La table `audit_log` est en ajout seul. Des triggers SQLite refusent `UPDATE` et `DELETE`.

Événements enregistrés notamment : connexion, déconnexion, consultation d'alerte, ouverture et lecture de dossier, note, changement d'état, décision d'analyste, lecture du journal d'audit, modification de la durée de session.

Chaque ligne contient l'acteur, le rôle, l'action, la ressource, le résultat, la date. Aucun mot de passe, aucun jeton, aucun numéro de compte complet n'y est écrit.

Les journaux applicatifs HTTP enregistrent l'identifiant de requête, la méthode, le statut et la durée. Ils n'enregistrent plus le chemin, afin d'éviter d'y recopier un identifiant de compte.

## Chiffrement et secrets

Mesures déjà présentes avant cette phase, et conservées :

- `.env` hors Git ;
- clés d'API lues dans l'environnement ;
- comparaison `secrets.compare_digest` ;
- CORS limité aux origines locales de la console ;
- SQLite local hors Git.

Mesures ajoutées :

- mots de passe hachés PBKDF2-SHA256, 200 000 itérations, sel aléatoire, bibliothèque standard ;
- jetons de session stockés uniquement sous forme de SHA-256 ;
- cookie `HttpOnly`, `SameSite=Lax` ;
- validation de longueur sur identifiants, mots de passe, commentaires et titres ;
- en-têtes `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`.

HTTPS n'est pas activé sur le poste local. En déploiement, le reverse proxy devra terminer TLS. Le cookie de session devra alors passer `Secure`. SQLite n'est pas chiffré au repos dans cette phase : le fichier `data/app/aml.db` doit rester hors Git et hors partage non maîtrisé. Aucune bibliothèque de chiffrement supplémentaire n'a été ajoutée.

## Privacy by Design

Finalité actuelle : aider une cellule pédagogique à prioriser des transactions synthétiques.

Données strictement nécessaires au fonctionnement actuel : identifiants de comptes synthétiques, scores, motifs SHAP, voisinage, décisions et dossiers.

Personnes autorisées : analyste, superviseur, administrateur, selon le tableau des rôles. Un automate muni de la clé de service reste un accès technique.

Durées de conservation : **à définir** avant tout jeu réel. Aujourd'hui, alertes, décisions, dossiers et audit restent dans SQLite local, sans purge automatique.

Suppression ou archivage : non automatisés. Une procédure devra distinguer l'archive d'enquête, le journal d'audit, et l'effacement demandé.

Risques principaux : consultation trop large des dossiers, fuite d'identifiant dans une liste ou un journal, usurpation d'identité analyste, session trop longue, copie de la base, commentaire libre contenant une donnée réelle.

## Correspondance avec la loi 09-08

Ces correspondances sont techniques et pédagogiques. Elles ne constituent pas un avis juridique.

| Principe ou exigence | Mesure actuelle | Limite |
| --- | --- | --- |
| Loyauté et finalité | Finalité AML documentée, pas de décision automatique | Jeu synthétique seulement |
| Proportionnalité / minimisation | Masquage des listes, audit sans compte complet | L'enquête autorisée conserve l'identifiant |
| Sécurité | Sessions, rôles, hachage, audit | Pas de TLS local, SQLite non chiffré |
| Durée de conservation | Point à définir documenté | Aucune purge |
| Droits des personnes | Sans objet tant qu'aucune personne réelle n'est traitée | À construire avant un jeu réel |
| Formalités CNDP | À étudier : déclaration ou autorisation selon le traitement réel | On ne peut pas conclure qu'une formalité est inutile |

Avant des données bancaires réelles, il faudra notamment : qualifier le responsable de traitement, la base légale, les sous-traitants, les transferts, la durée, les droits d'accès et de rectification, l'analyse d'impact si elle est requise, et la formalité CNDP applicable. L'absence de formalité ne peut pas être présumée.

## Préparation d'un futur LLM local

Aucun LLM n'est implémenté dans cette phase.

Architecture cible, documentaire seulement :

- aucun envoi de donnée bancaire à un fournisseur externe ;
- contexte transmis au modèle local réduit au dossier autorisé, avec identifiants masqués lorsque l'enquête n'exige pas l'identifiant complet ;
- exécution dans un environnement maîtrisé par l'organisation ;
- le LLM respecte le rôle et le dossier déjà autorisés par l'API ;
- chaque sollicitation et chaque réponse sont journalisées, sans secret ;
- le LLM ne prend jamais une décision AML.

## Analyse des risques de régression

- Les tests console continuent d'utiliser `X-API-Key`.
- Le classement officiel reste le mode par défaut.
- Le graphe conserve les identifiants complets, nécessaires à NetworkX.
- La console bureau exige désormais une session, comme la console compacte.

## Résultats des tests

Exécutés le 2026-12-24 :

- `python -m ruff check src tests scripts` : aucune erreur ;
- `python -m pytest -q` : 60 tests réussis ;
- `npm run build` dans `web/` : TypeScript et build Vite réussis ;
- aucun test frontend unitaire n'est configuré dans `web/package.json`.

Couverture ajoutée : authentification, autorisation par rôle, accès interdit, masquage, absence de secrets dans l'audit, traçabilité, protection des dossiers, validation des entrées, contrat AML via clé de service, empreintes du champion et `reports/metrics.json`.

Empreintes inchangées :

- `artifacts/champion/model.joblib` : `72028d0d32817ce90042ba2268775287bafbbc82e0fed83d58f43b040707dc7f`
- `artifacts/champion/preprocessor.joblib` : `19ef245eb52c07e2cf7fd268cda15dc7970628d1806817eea1170b33a22b9557`
- `artifacts/champion/threshold.json` : `6c0a683eea426bafbf968752769b2221be430985d07a6756538fb58075552888`
- `artifacts/champion/feature_schema.json` : `4ae73e73db344a732343ea12e9d643a95abd7c713ce5454effc2f376e1f1b254`
- `reports/metrics.json` : `83b2719582ec96c359e529322e34c76930a67ba821ce2288073eb0deff86d486`

`ranking_mode()` vaut `official`. K reste 300. Le ROC AUC officiel reste 0,9148402970666824.

## Limites

Le projet n'est pas déclaré conforme à la loi 09-08. Les comptes de démonstration, le HTTP local, l'absence de chiffrement SQLite au repos, l'absence de politique de conservation, et le caractère synthétique des données empêchent toute conclusion de conformité.
