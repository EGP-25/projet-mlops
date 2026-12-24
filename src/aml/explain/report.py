"""Rapport d'investigation d'une alerte, en JSON ou en HTML."""

from __future__ import annotations

from datetime import UTC, datetime
from html import escape

DISCLAIMER = (
    "Ce rapport reprend un signal statistique et le voisinage des virements déjà connus. "
    "Il ne constitue pas une preuve d'irrégularité. La décision reste celle de l'analyste."
)


def build_report(
    alert: dict,
    decisions: list[dict],
    graph: dict | None,
    graph_error: str | None = None,
    explanation: dict | None = None,
) -> dict:
    """Assemble le rapport à partir de l'alerte, du journal et du graphe."""
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "disclaimer": DISCLAIMER,
        "alert": {
            "alert_id": alert["alert_id"],
            "tx_id": alert["tx_id"],
            "account_id": alert["account_id"],
            "scoring_date": alert["scoring_date"],
            "risk_score": alert["risk_score"],
            "raw_score": alert.get("raw_score"),
            "ranking_score": alert.get("ranking_score", alert["risk_score"]),
            "ranking_method": alert.get("ranking_method", "official"),
            "ranking_label": alert.get("ranking_label", "Classement officiel"),
            "threshold": alert["threshold"],
            "status": alert["status"],
            "model_version": alert["model_version"],
            "reasons": alert.get("reasons", []),
        },
        "explanation": explanation,
        "decisions": decisions,
        "graph": graph,
        "graph_error": graph_error,
    }


def render_report_html(report: dict) -> str:
    """Rend un HTML autonome, sans donnée hors du rapport."""
    alert = report["alert"]
    reasons = "".join(
        f"<li>{escape(str(reason.get('text') or 'Motif à vérifier'))}</li>" for reason in alert.get("reasons", [])
    ) or "<li>Aucun motif enregistré.</li>"
    decisions = "".join(
        (
            "<li>"
            f"{escape(str(item.get('decided_at', '')))} · "
            f"{escape(str(item.get('analyst_id', '')))} · "
            f"{escape(str(item.get('decision', '')))}"
            f"{' · ' + escape(str(item.get('comment'))) if item.get('comment') else ''}"
            "</li>"
        )
        for item in report.get("decisions", [])
    ) or "<li>Aucune décision enregistrée.</li>"
    graph = report.get("graph")
    if graph:
        cycles = "".join(f"<li>{escape(' → '.join(cycle))}</li>" for cycle in graph.get("cycles", []))
        if not cycles:
            cycles = "<li>Aucun cycle court autour de ce virement.</li>"
        edges = "".join(
            (
                "<li>"
                f"{escape(str(edge['src_account']))} → {escape(str(edge['dst_account']))} · "
                f"{escape(str(edge['n_transfers']))} virement(s) · "
                f"{float(edge['amount_paid']):.2f}"
                f"{' · virement signalé' if edge.get('alert_edge') else ''}"
                "</li>"
            )
            for edge in graph.get("edges", [])
        ) or "<li>Aucun virement voisin dans la fenêtre.</li>"
        graph_html = (
            f"<p>Fenêtre {escape(str(graph.get('lookback')))} jusqu'au {escape(str(graph.get('ts')))}.</p>"
            f"<p>Émetteur {escape(str(graph.get('src_account')))} · "
            f"bénéficiaire {escape(str(graph.get('dst_account')))} · "
            f"montant {float(graph.get('amount_paid', 0)):.2f}</p>"
            f"<h3>Cycles</h3><ul>{cycles}</ul><h3>Virements retenus</h3><ul>{edges}</ul>"
        )
    else:
        graph_html = f"<p>{escape(str(report.get('graph_error') or 'Graphe indisponible.'))}</p>"
    explanation = report.get("explanation") or {}
    model = explanation.get("model") or {}
    history = explanation.get("history") or {}
    scores = explanation.get("scores") or {}
    if model.get("available"):
        top = "".join(
            (
                "<li>"
                f"{escape(str(item.get('feature')))} · valeur {escape(str(item.get('value')))} · "
                f"contribution {escape(str(item.get('shap')))}"
                "</li>"
            )
            for item in (model.get("contributions") or [])[:8]
        ) or "<li>Aucune contribution calculée.</li>"
        model_html = (
            f"<p>{escape(str(model.get('disclaimer') or explanation.get('disclaimer') or ''))}</p>"
            f"<p>Score historique {escape(str(scores.get('risk_score', alert.get('risk_score'))))} · "
            f"score brut {escape(str(scores.get('raw_score', alert.get('raw_score'))))}</p>"
            f"<p>Valeur de base {escape(str(model.get('base_value')))} · "
            f"score brut reconstruit {escape(str(model.get('reconstructed_raw_score')))}</p>"
            f"<ul>{top}</ul>"
        )
    else:
        fallback = "".join(
            f"<li>{escape(str(reason.get('text') or 'Motif à vérifier'))}</li>"
            for reason in (model.get("fallback_reasons") or alert.get("reasons") or [])
        ) or "<li>Aucun motif enregistré.</li>"
        model_html = (
            f"<p>{escape(str(model.get('fallback_message') or 'L’explication complète n’est pas disponible.'))}</p>"
            f"<ul>{fallback}</ul>"
        )
    if history.get("available"):
        outgoing = history.get("outgoing") or {}
        history_html = (
            f"<p>Uniquement les virements strictement antérieurs à {escape(str(history.get('cutoff')))}.</p>"
            f"<p>{escape(str(history.get('n_prior_transfers')))} virement(s) antérieur(s) · "
            f"sorties {escape(str(outgoing.get('n')))} · "
            f"moyenne {escape(str(outgoing.get('mean')))}</p>"
        )
    else:
        history_html = f"<p>{escape(str(history.get('reason') or 'Contexte historique indisponible.'))}</p>"
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8" />
  <title>Rapport alerte {escape(str(alert['alert_id']))}</title>
</head>
<body>
  <h1>Rapport d'investigation · alerte {escape(str(alert['alert_id']))}</h1>
  <p>{escape(str(report['disclaimer']))}</p>
  <p>Généré le {escape(str(report['generated_at']))}</p>
  <h2>Alerte</h2>
  <ul>
    <li>Transaction {escape(str(alert['tx_id']))}</li>
    <li>Compte {escape(str(alert['account_id']))}</li>
    <li>Jour {escape(str(alert['scoring_date']))}</li>
    <li>Score historique {escape(str(alert['risk_score']))}</li>
    <li>Score brut {escape(str(alert.get('raw_score')))}</li>
    <li>{escape(str(alert.get('ranking_label') or 'Classement officiel'))} · score de classement
    {escape(str(alert.get('ranking_score', alert['risk_score'])))}</li>
    <li>Seuil {escape(str(alert['threshold']))}</li>
    <li>Modèle {escape(str(alert['model_version']))}</li>
    <li>État {escape(str(alert['status']))}</li>
  </ul>
  <h2>Motifs enregistrés</h2>
  <ul>{reasons}</ul>
  <h2>Explication du modèle</h2>
  {model_html}
  <h2>Contexte historique</h2>
  {history_html}
  <h2>Voisinage</h2>
  {graph_html}
  <h2>Décisions</h2>
  <ol>{decisions}</ol>
</body>
</html>
"""
