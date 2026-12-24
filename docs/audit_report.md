# Rapport d'audit : HI-Small_Trans.csv

- Taille du fichier : 475.7 Mo
- Colonnes (11) : timestamp, from_bank, account_from, to_bank, account_to, amount_received, receiving_currency, amount_paid, payment_currency, payment_format, is_laundering
- Détection : temps=`timestamp`, émetteur=`account_from`, destinataire=`account_to`, label=`is_laundering`

## 1. Volume et qualité

- Lignes lues : 5,078,345
- Comptes distincts : 515,080 (496,995 émetteurs, 420,636 destinataires)
- Cas positifs : 5,177 (0.1019%)

Valeurs manquantes par colonne (en % des lignes) :

- aucune

Aperçu (3 premières lignes) :

```
       timestamp  from_bank account_from  to_bank account_to  amount_received receiving_currency  amount_paid payment_currency payment_format  is_laundering
2022/09/01 00:20         10    8000EBD30       10  8000EBD30          3697.34          US Dollar      3697.34        US Dollar   Reinvestment              0
2022/09/01 00:20       3208    8000F4580        1  8000F5340             0.01          US Dollar         0.01        US Dollar         Cheque              0
2022/09/01 00:00       3209    8000F4670     3209  8000F4670         14675.57          US Dollar     14675.57        US Dollar   Reinvestment              0
```

## 2. Distribution dans le temps

- Début : 2022-09-01, fin : 2022-09-18

| Tranche | Début | Lignes | Positifs | Taux |
|---|---|---|---|---|
| 1 | 2022-09-01 | 1,698,563 | 646 | 0.038% |
| 2 | 2022-09-02 | 495,808 | 693 | 0.140% |
| 3 | 2022-09-04 | 729,551 | 783 | 0.107% |
| 4 | 2022-09-06 | 855,992 | 926 | 0.108% |
| 5 | 2022-09-08 | 987,489 | 960 | 0.097% |
| 6 | 2022-09-09 | 310,078 | 659 | 0.213% |
| 7 | 2022-09-11 | 490 | 290 | 59.184% |
| 8 | 2022-09-13 | 251 | 145 | 57.769% |
| 9 | 2022-09-15 | 87 | 51 | 58.621% |
| 10 | 2022-09-16 | 36 | 24 | 66.667% |

## 2 bis. Jour par jour

| Jour | Date | Lignes | Positifs | Taux |
|---|---|---|---|---|
| 1 | 2022-09-01 | 1,114,921 | 322 | 0.03% |
| 2 | 2022-09-02 | 754,449 | 408 | 0.05% |
| 3 | 2022-09-03 | 207,382 | 391 | 0.19% |
| 4 | 2022-09-04 | 207,430 | 407 | 0.20% |
| 5 | 2022-09-05 | 482,650 | 471 | 0.10% |
| 6 | 2022-09-06 | 482,089 | 531 | 0.11% |
| 7 | 2022-09-07 | 482,751 | 497 | 0.10% |
| 8 | 2022-09-08 | 482,773 | 539 | 0.11% |
| 9 | 2022-09-09 | 654,467 | 514 | 0.08% |
| 10 | 2022-09-10 | 208,325 | 442 | 0.21% |
| 11 | 2022-09-11 | 396 | 232 | 58.59% (atypique) |
| 12 | 2022-09-12 | 281 | 170 | 60.50% (atypique) |
| 13 | 2022-09-13 | 184 | 106 | 57.61% (atypique) |
| 14 | 2022-09-14 | 121 | 70 | 57.85% (atypique) |
| 15 | 2022-09-15 | 46 | 28 | 60.87% (atypique) |
| 16 | 2022-09-16 | 46 | 26 | 56.52% (atypique) |
| 17 | 2022-09-17 | 23 | 15 | 65.22% (atypique) |
| 18 | 2022-09-18 | 11 | 8 | 72.73% (atypique) |

- Positifs par jour (moyenne) : 287.6
- Rappel maximal atteignable pour K alertes par jour (plafond = K / positifs par jour) :
  - K = 50 : 17%
  - K = 100 : 35%
  - K = 200 : 70%
  - K = 500 : 100%
  - K = 1000 : 100%

## 3. Découpage temporel proposé

Découpage 60% / 20% / 20% de la durée, avec un trou de 24 h entre périodes (délai de confirmation des labels).

| Période | Lignes | Positifs | Taux |
|---|---|---|---|
| entraînement | 5,077,481 | 4,667 | 0.092% |
| validation | 417 | 241 | 57.794% |
| test | 67 | 42 | 62.687% |

- Émetteurs du test jamais vus à l'entraînement : 0.0% (0 sur 11)

## 4. Verdict

**NO-GO** pour ce jeu de données :

- BLOQUANT : Période de test : 42 positifs (minimum visé : 100).
- Attention : Jours atypiques (taux de positifs > 20% ou volume < 2 % de la médiane) : 2022-09-11, 2022-09-12, 2022-09-13, 2022-09-14, 2022-09-15, 2022-09-16, 2022-09-17, 2022-09-18. Une queue artificielle peut fausser l'évaluation : envisager `data.end_date` dans params.yaml.

### À vérifier à la main (le script ne peut pas le faire)

- Les labels sont ceux d'un générateur synthétique, pas de dossiers confirmés.
- Un même circuit de blanchiment ne doit pas être coupé entre entraînement et test : si un fichier de motifs (patterns) existe, regroupe les transactions par circuit et vérifie dans quelle période tombe chaque circuit.
- Aucune variable ne doit utiliser une information postérieure à la transaction.
- Licence, provenance et date de téléchargement à noter dans le README.