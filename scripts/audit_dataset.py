#!/usr/bin/env python3
"""
Audit d'un jeu de données de transactions pour le projet AML.

Usage :
    python audit_dataset.py data/HI-Small_Trans.csv
    python audit_dataset.py data/PS_log.csv --time step --src nameOrig --dst nameDest --label isFraud

Le script lit le fichier par morceaux (il supporte les gros CSV), puis écrit
un rapport audit_report.md avec un verdict GO / GO AVEC RÉSERVES / NO-GO.
Les seuils sont indicatifs : ils se règlent avec les options --min-pos-*.
"""
import argparse
import csv
import sys
from pathlib import Path

import numpy as np
import pandas as pd

# Noms de colonnes reconnus automatiquement (IBM AML, PaySim, génériques)
CANDIDATES = {
    "time": ["timestamp", "datetime", "date", "step", "time"],
    "src": ["account_from", "nameorig", "sender", "source", "from_account", "orig"],
    "dst": ["account_to", "namedest", "receiver", "target", "to_account", "dest"],
    "label": ["is_laundering", "isfraud", "is_fraud", "label", "laundering"],
}


def norm(name):
    return name.strip().lower().replace(" ", "_")


def unique_names(header):
    """Normalise l'en-tête. IBM AML a deux colonnes 'Account' (émetteur puis destinataire)."""
    low = [norm(c) for c in header]
    out, seen = [], {}
    for c in low:
        if low.count(c) > 1:
            k = seen.get(c, 0)
            seen[c] = k + 1
            c = f"{c}_{'from' if k == 0 else 'to'}" if c == "account" else f"{c}_{k + 1}"
        out.append(c)
    return out


def detect(cols, key):
    for cand in CANDIDATES[key]:
        if cand in cols:
            return cand
    return None


def to_seconds(s, numeric):
    if numeric:
        return pd.to_numeric(s, errors="coerce").astype("float64")
    d = pd.to_datetime(s, errors="coerce")
    return ((d - pd.Timestamp("1970-01-01")) / pd.Timedelta(seconds=1)).astype("float64")


def write_report(path, lines):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("path", help="fichier CSV, ou dossier pour lister son contenu")
    ap.add_argument("--time"), ap.add_argument("--src"), ap.add_argument("--dst"), ap.add_argument("--label")
    ap.add_argument("--chunk", type=int, default=500_000, help="lignes par morceau")
    ap.add_argument("--nrows", type=int, default=None, help="limiter le nombre de lignes (test rapide)")
    ap.add_argument("--train", type=float, default=0.6, help="part de la période pour l'entraînement")
    ap.add_argument("--valid", type=float, default=0.2, help="part de la période pour la validation")
    ap.add_argument("--embargo-hours", type=float, default=24.0,
                    help="trou entre périodes, en heures, pour tenir compte du délai de confirmation des labels")
    ap.add_argument("--tail-rate", type=float, default=0.2,
                    help="taux de positifs journalier au-dessus duquel un jour est signalé comme atypique")
    ap.add_argument("--min-pos-total", type=int, default=500)
    ap.add_argument("--min-pos-split", type=int, default=100)
    ap.add_argument("--out", default="docs/audit_report.md")
    args = ap.parse_args()

    p = Path(args.path)
    if p.is_dir():
        print(f"Contenu de {p} :")
        for f in sorted(p.iterdir()):
            if f.is_file():
                print(f"  {f.name:45s} {f.stat().st_size / 1e6:10.1f} Mo")
        print("\nRelance le script avec le fichier de transactions en argument.")
        return
    if not p.exists():
        sys.exit(f"Fichier introuvable : {p}")

    # --- En-tête et détection des colonnes -------------------------------
    with open(p, newline="", encoding="utf-8") as f:
        header = next(csv.reader(f))
    names = unique_names(header)
    tcol = norm(args.time) if args.time else detect(names, "time")
    scol = norm(args.src) if args.src else detect(names, "src")
    dcol = norm(args.dst) if args.dst else detect(names, "dst")
    lcol = norm(args.label) if args.label else detect(names, "label")

    L = []  # lignes du rapport

    def out(line=""):
        print(line)
        L.append(line)

    out(f"# Rapport d'audit : {p.name}\n")
    out(f"- Taille du fichier : {p.stat().st_size / 1e6:.1f} Mo")
    out(f"- Colonnes ({len(names)}) : {', '.join(names)}")
    out(f"- Détection : temps=`{tcol}`, émetteur=`{scol}`, destinataire=`{dcol}`, label=`{lcol}`")

    issues, warnings = [], []
    for key, col in [("temps", tcol), ("émetteur", scol), ("destinataire", dcol), ("label", lcol)]:
        if col is None or col not in names:
            issues.append(f"Colonne {key} introuvable : précise-la avec --time/--src/--dst/--label.")
    if issues:
        out("\n## Verdict : NO-GO\n")
        for i in issues:
            out(f"- {i}")
        write_report(args.out, L)
        return

    str_types = {scol: str, dcol: str}

    # --- Passe 1 : comptages, valeurs manquantes, temps et labels ---------
    miss = pd.Series(dtype="float64")
    n_rows, numeric = 0, None
    times, labels = [], []
    accounts_src, accounts_dst = set(), set()
    first = None
    reader = pd.read_csv(p, names=names, header=0, chunksize=args.chunk,
                         nrows=args.nrows, dtype=str_types)
    for chunk in reader:
        if first is None:
            first = chunk.head(3)
            numeric = pd.api.types.is_numeric_dtype(chunk[tcol])
        n_rows += len(chunk)
        miss = miss.add(chunk.isna().sum(), fill_value=0)
        times.append(to_seconds(chunk[tcol], numeric).to_numpy())
        labels.append(pd.to_numeric(chunk[lcol], errors="coerce").to_numpy())
        accounts_src.update(chunk[scol].dropna().unique())
        accounts_dst.update(chunk[dcol].dropna().unique())

    t = np.concatenate(times)
    y = np.concatenate(labels)
    ok = ~np.isnan(t) & ~np.isnan(y)
    bad_label = set(np.unique(y[~np.isnan(y)])) - {0, 1}
    if bad_label:
        warnings.append(f"Valeurs de label inattendues (autres que 0/1) : {sorted(bad_label)[:5]}")
    pos = int(np.nansum(y == 1))
    rate = pos / max(n_rows, 1)

    out("\n## 1. Volume et qualité\n")
    out(f"- Lignes lues : {n_rows:,}")
    out(f"- Comptes distincts : {len(accounts_src | accounts_dst):,} "
        f"({len(accounts_src):,} émetteurs, {len(accounts_dst):,} destinataires)")
    out(f"- Cas positifs : {pos:,} ({rate:.4%})")
    out("\nValeurs manquantes par colonne (en % des lignes) :\n")
    for c, v in miss.sort_values(ascending=False).items():
        if v > 0:
            out(f"- `{c}` : {100 * v / n_rows:.2f} %")
            if c in (tcol, scol, dcol, lcol) and v / n_rows > 0.05:
                warnings.append(f"Plus de 5 % de valeurs manquantes dans `{c}`.")
    if miss.sum() == 0:
        out("- aucune")
    out("\nAperçu (3 premières lignes) :\n")
    out("```\n" + first.to_string(index=False) + "\n```")

    if pos < args.min_pos_total:
        issues.append(f"Seulement {pos} cas positifs (minimum visé : {args.min_pos_total}).")
    if rate > 0.05:
        warnings.append(f"Taux de positifs de {rate:.2%} : très supérieur à la réalité du blanchiment.")

    # --- Distribution temporelle ----------------------------------------
    tv, yv = t[ok], y[ok]
    tmin, tmax = float(tv.min()), float(tv.max())
    span = tmax - tmin

    def fmt(x):
        return f"{x:.0f}" if numeric else pd.to_datetime(x, unit="s").strftime("%Y-%m-%d")

    out("\n## 2. Distribution dans le temps\n")
    out(f"- Début : {fmt(tmin)}, fin : {fmt(tmax)}")
    edges = np.linspace(tmin, tmax, 11)
    rows_h, _ = np.histogram(tv, bins=edges)
    pos_h, _ = np.histogram(tv[yv == 1], bins=edges)
    out("\n| Tranche | Début | Lignes | Positifs | Taux |\n|---|---|---|---|---|")
    for i in range(10):
        r = pos_h[i] / rows_h[i] if rows_h[i] else 0
        out(f"| {i + 1} | {fmt(edges[i])} | {rows_h[i]:,} | {pos_h[i]:,} | {r:.3%} |")

    # --- Jour par jour : détection d'une queue artificielle et plafond de rappel ---
    day_len = 24.0 if numeric else 86400.0
    day_idx = np.floor((tv - tmin) / day_len).astype(int)
    n_days = int(day_idx.max()) + 1
    d_rows = np.bincount(day_idx, minlength=n_days)
    d_pos = np.bincount(day_idx[yv == 1], minlength=n_days)
    d_rate = np.divide(d_pos, d_rows, out=np.zeros(n_days), where=d_rows > 0)
    med_rows = float(np.median(d_rows[d_rows > 0]))
    flagged = [i for i in range(n_days)
               if d_rows[i] > 0 and (d_rate[i] > args.tail_rate or d_rows[i] < 0.02 * med_rows)]
    out("\n## 2 bis. Jour par jour\n")
    shown = list(range(n_days)) if n_days <= 40 else list(range(5)) + list(range(n_days - 10, n_days))
    out("| Jour | Date | Lignes | Positifs | Taux |\n|---|---|---|---|---|")
    for i in shown:
        mark = " (atypique)" if i in flagged else ""
        out(f"| {i + 1} | {fmt(tmin + i * day_len)} | {d_rows[i]:,} | {d_pos[i]:,} | {d_rate[i]:.2%}{mark} |")
    ppd = pos / n_days
    out(f"\n- Positifs par jour (moyenne) : {ppd:.1f}")
    if ppd > 0:
        out("- Rappel maximal atteignable pour K alertes par jour (plafond = K / positifs par jour) :")
        for k in (50, 100, 200, 500, 1000):
            out(f"  - K = {k} : {min(1.0, k / ppd):.0%}")
    if flagged:
        days = ", ".join(fmt(tmin + i * day_len) for i in flagged[:8])
        warnings.append(
            f"Jours atypiques (taux de positifs > {args.tail_rate:.0%} ou volume < 2 % de la médiane) : {days}. "
            "Une queue artificielle peut fausser l'évaluation : envisager `data.end_date` dans params.yaml."
        )

    # --- Faisabilité du découpage temporel ----------------------------------
    c1 = tmin + span * args.train
    c2 = tmin + span * (args.train + args.valid)
    e = args.embargo_hours * (1.0 if numeric else 3600.0)  # temps numérique = heures (ex. PaySim)
    masks = {
        "entraînement": tv < c1,
        "validation": (tv >= c1 + e) & (tv < c2),
        "test": tv >= c2 + e,
    }
    out("\n## 3. Découpage temporel proposé\n")
    out(f"Découpage {args.train:.0%} / {args.valid:.0%} / {1 - args.train - args.valid:.0%} de la durée, "
        f"avec un trou de {args.embargo_hours:g} h entre périodes (délai de confirmation des labels).\n")
    out("| Période | Lignes | Positifs | Taux |\n|---|---|---|---|")
    for name, m in masks.items():
        n_m, p_m = int(m.sum()), int((yv[m] == 1).sum())
        out(f"| {name} | {n_m:,} | {p_m:,} | {p_m / max(n_m, 1):.3%} |")
        if name != "entraînement" and p_m < args.min_pos_split:
            issues.append(f"Période de {name} : {p_m} positifs (minimum visé : {args.min_pos_split}).")

    # --- Passe 2 : comptes du test jamais vus à l'entraînement -------------
    seen, test_src = set(), set()
    for chunk in pd.read_csv(p, names=names, header=0, chunksize=args.chunk, nrows=args.nrows,
                             dtype=str_types, usecols=[tcol, scol, dcol]):
        tt = to_seconds(chunk[tcol], numeric)
        m_tr = (tt < c1).to_numpy()
        seen.update(chunk.loc[m_tr, scol].dropna().unique())
        seen.update(chunk.loc[m_tr, dcol].dropna().unique())
        m_te = (tt >= c2 + e).to_numpy()
        test_src.update(chunk.loc[m_te, scol].dropna().unique())
    unseen = len(test_src - seen) / max(len(test_src), 1)
    out(f"\n- Émetteurs du test jamais vus à l'entraînement : {unseen:.1%} "
        f"({len(test_src - seen):,} sur {len(test_src):,})")
    if unseen > 0.5:
        warnings.append(f"{unseen:.0%} des comptes du test sont nouveaux : "
                        "les agrégations par compte seront souvent vides (démarrage à froid).")

    # --- Verdict -----------------------------------------------------------
    out("\n## 4. Verdict\n")
    if issues:
        out("**NO-GO** pour ce jeu de données :\n")
    elif warnings:
        out("**GO AVEC RÉSERVES** :\n")
    else:
        out("**GO** : les contrôles automatiques sont passés.\n")
    for i in issues:
        out(f"- BLOQUANT : {i}")
    for w in warnings:
        out(f"- Attention : {w}")
    out("\n### À vérifier à la main (le script ne peut pas le faire)\n")
    out("- Les labels sont ceux d'un générateur synthétique, pas de dossiers confirmés.")
    out("- Un même circuit de blanchiment ne doit pas être coupé entre entraînement et test : "
        "si un fichier de motifs (patterns) existe, regroupe les transactions par circuit "
        "et vérifie dans quelle période tombe chaque circuit.")
    out("- Aucune variable ne doit utiliser une information postérieure à la transaction.")
    out("- Licence, provenance et date de téléchargement à noter dans le README.")

    write_report(args.out, L)
    print(f"\nRapport écrit dans {args.out}")


if __name__ == "__main__":
    main()
