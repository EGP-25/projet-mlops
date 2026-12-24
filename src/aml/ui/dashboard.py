"""Tableau de bord Streamlit de la cellule de conformité."""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
import pandas as pd
import streamlit as st

from aml.alerts.repository import AlertRepository
from aml.paths import ROOT
from aml.serving.settings import load_local_env

load_local_env()

BANNER = (
    "Ces alertes sont des signaux statistiques à vérifier, pas des preuves d'irrégularité. "
    "Toute décision relève de l'analyste."
)
PAGE_SIZE = 20


def _db_path() -> Path:
    return Path(os.environ.get("AML_DB_PATH", str(ROOT / "data" / "app" / "aml.db")))


def _api_headers() -> dict[str, str]:
    key = os.environ.get("AML_API_KEYS", "").split(",")[0].strip()
    return {"X-API-Key": key} if key else {}


def _model_banner() -> str:
    url = os.environ.get("AML_API_URL", "http://localhost:8000")
    try:
        health = httpx.get(url + "/health", timeout=2)
        if health.status_code != 200:
            return "API injoignable — lecture seule sur les alertes déjà stockées"
        info = httpx.get(url + "/v1/model-info", headers=_api_headers(), timeout=2)
        if info.status_code == 200:
            payload = info.json()
            return f"{payload.get('model_version', 'inconnue')} — seuil {payload.get('threshold')}"
        return str(health.json().get("model_version", "inconnue"))
    except Exception:
        return "API injoignable — lecture seule sur les alertes déjà stockées"


def _rescore(tx_id: int) -> None:
    url = os.environ.get("AML_API_URL", "http://localhost:8000")
    try:
        response = httpx.get(f"{url}/v1/transactions/{tx_id}/score", headers=_api_headers(), timeout=5)
        if response.status_code == 200:
            st.json(response.json())
        else:
            st.error("Le re-score a été refusé par l'API.")
    except Exception:
        st.error("API injoignable : le re-score de démonstration est indisponible.")


def main() -> None:
    st.set_page_config(page_title="AML Intelligence", layout="wide")
    st.title("AML Intelligence")
    st.warning(BANNER)
    st.caption(f"Version du modèle : {_model_banner()}")

    db_path = _db_path()
    if not db_path.exists():
        st.error("Base absente. Lancez `python scripts/init_db.py` puis le flux de scoring quotidien.")
        return

    repo = AlertRepository(db_path)
    page = st.sidebar.radio("Navigation", ["File d'alertes", "Comptes", "Surveillance", "Modèle"])

    if page == "File d'alertes":
        alerts = repo.list_alerts()
        if not alerts:
            st.info("Aucune alerte stockée.")
            return
        frame = pd.DataFrame(alerts)
        days = ["tous"] + sorted(frame["scoring_date"].unique().tolist())
        day = st.selectbox("Jour", days)
        status = st.selectbox("Statut", ["tous", "open", "in_investigation", "closed"])
        min_score = st.slider("Score minimal", 0.0, 1.0, 0.0, 0.01)
        view = frame.loc[frame["risk_score"] >= min_score]
        if day != "tous":
            view = view.loc[view["scoring_date"] == day]
        if status != "tous":
            view = view.loc[view["status"] == status]
        pages = max(1, (len(view) + PAGE_SIZE - 1) // PAGE_SIZE)
        page_no = st.number_input("Page", min_value=1, max_value=pages, value=1, step=1)
        start = (int(page_no) - 1) * PAGE_SIZE
        st.dataframe(view.iloc[start : start + PAGE_SIZE], use_container_width=True)
        if view.empty:
            return
        alert_id = st.number_input("Identifiant d'alerte", min_value=int(view["alert_id"].min()), step=1)
        alert = repo.get_alert(int(alert_id))
        if alert:
            st.subheader(f"Alerte {alert_id}")
            st.write(f"Transaction {alert['tx_id']} — score {alert['risk_score']:.3f}")
            st.write(f"Version du modèle : {alert['model_version']}")
            reasons = json.loads(alert["reasons_json"])
            for reason in reasons:
                st.write(f"- {reason.get('text', reason)}")
            history = repo.get_account_history(alert["account_id"])
            st.write("Historique récent du compte")
            st.dataframe(pd.DataFrame(history), use_container_width=True)
            if st.button("Re-scorer"):
                _rescore(int(alert["tx_id"]))
            with st.form("decision"):
                analyst = st.text_input("Identifiant analyste")
                decision = st.selectbox("Décision", ["needs_investigation", "accepted", "rejected"])
                comment = st.text_area("Commentaire")
                submitted = st.form_submit_button("Enregistrer la décision")
            if submitted:
                if not analyst:
                    st.error("L'identifiant analyste est obligatoire.")
                else:
                    repo.add_decision(int(alert_id), analyst, decision, comment, str(alert["model_version"]))
                    st.success("Décision enregistrée. Le journal n'est jamais modifié.")

    elif page == "Comptes":
        summary = repo.account_summary()
        st.dataframe(pd.DataFrame(summary), use_container_width=True)
        if summary:
            account = st.selectbox("Compte émetteur", [row["account_id"] for row in summary])
            st.dataframe(pd.DataFrame(repo.get_account_history(account)), use_container_width=True)

    elif page == "Surveillance":
        reports = repo.latest_drift_reports()
        if not reports:
            st.info("Aucun rapport de dérive pour le moment.")
        else:
            latest = reports[0]
            st.write(f"Statut : {latest['status']}")
            st.write(f"Part de variables en dérive : {latest['drift_share']}")
            chart = pd.DataFrame(reports).sort_values("report_id")
            st.line_chart(chart.set_index("report_date")["drift_share"])
            if latest.get("html_path"):
                st.write(f"Rapport : {latest['html_path']}")

    else:
        metrics_path = ROOT / "reports" / "metrics.json"
        if metrics_path.exists():
            st.json(json.loads(metrics_path.read_text(encoding="utf-8")))
        else:
            st.info("Métriques indisponibles tant que l'évaluation n'a pas été lancée.")
        st.markdown("Voir `MODEL_CARD.md` pour les usages interdits et la revue humaine obligatoire.")


if __name__ == "__main__":
    main()
