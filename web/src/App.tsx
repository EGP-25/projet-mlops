import { useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { flushSync } from "react-dom";
import {
  addCaseEvent,
  createAdminUser,
  createCase,
  getAdminUsers,
  getAccount,
  getAccounts,
  getAlert,
  getAlertExplanation,
  getAlertGraph,
  getAlertNetwork,
  getAlertReport,
  getAlertReportHtml,
  getAlerts,
  getAuditLog,
  getCases,
  getDrift,
  getHealth,
  getMe,
  getModel,
  getOverview,
  getSecuritySettings,
  logout,
  rescore,
  saveDecision,
  setSessionHours,
  type AccountSummary,
  type AdminUser,
  type Alert,
  type AlertExplanation,
  type AlertGraph,
  type AlertNetwork,
  type AuditEvent,
  type NetworkLookback,
  type CaseFile,
  type InvestigationReport,
  type Decision,
  type DriftReport,
  type ModelInfo,
  type Overview,
  type Reason,
  type SessionUser,
} from "./api";
import { GraphView } from "./GraphView";
import { NetworkPanel } from "./NetworkPanel";
import { CompactGate, clearCompactSession } from "./CompactGate";

type View = "home" | "alerts" | "accounts" | "journal" | "cases" | "monitoring" | "model" | "admin";

const STATUS_LABEL: Record<string, string> = {
  open: "À traiter",
  in_investigation: "En investigation",
  closed: "Clôturée",
};
const DECISION_LABEL: Record<string, string> = {
  needs_investigation: "À investiguer",
  accepted: "Signal retenu",
  rejected: "Signal écarté",
};
const DRIFT_LABEL: Record<string, string> = {
  ok: "Stable",
  warning: "Vigilance",
  retrain_recommended: "Réentraînement recommandé",
};
const CASE_LABEL: Record<string, string> = {
  open: "Ouvert",
  assigned: "Assigné",
  investigating: "En cours",
  escalated: "Escaladé",
  closed: "Clôturé",
};
const CASE_ACTION_LABEL: Record<string, string> = {
  open: "Ouverture",
  assign: "Assignation",
  start: "Début d'examen",
  escalate: "Escalade",
  close: "Clôture",
  note: "Note",
};
const METRIC_LABEL: Record<string, string> = {
  k: "Plafond K",
  threshold: "Seuil",
  pr_auc: "PR-AUC",
  roc_auc: "ROC-AUC",
  recall_at_k: "Rappel à K",
  precision_at_k: "Précision à K",
  max_recall_at_k: "Rappel maximal à K",
  end_date: "Dernier jour",
  n_test: "Transactions de test",
  test_positives: "Positifs de test",
  circuit_recall_at_k: "Rappel des circuits à K",
  baseline_v0_recall_at_k: "Rappel de la référence",
  gain_vs_baseline_v0: "Gain contre la référence",
  logreg_full_recall_at_k: "Rappel de la régression logistique",
};

function formatScore(value: number): string {
  return value.toFixed(3);
}

function rankingScore(alert: Alert): number {
  return alert.ranking_score ?? alert.risk_score;
}

function formatRankingScore(alert: Alert): string {
  const value = rankingScore(alert);
  if (alert.ranking_method === "raw_score") {
    return value.toLocaleString("fr-FR", { maximumFractionDigits: 3 });
  }
  if (value > 0.999 && value <= 1) {
    return String(value);
  }
  return value.toFixed(3);
}

function formatChartValue(value: number, experimental: boolean): string {
  if (experimental) {
    return value.toLocaleString("fr-FR", { maximumFractionDigits: 2 });
  }
  if (value > 0.999 && value <= 1) {
    return String(value);
  }
  return value.toFixed(3);
}

function rankingCaption(method?: string, label?: string): string {
  if (label) return label;
  return method === "raw_score" ? "Classement expérimental" : "Classement officiel";
}

function formatShap(value: number): string {
  return value.toLocaleString("fr-FR", { maximumFractionDigits: 3 });
}

function formatFact(value: string | number | boolean | null | undefined): string {
  if (value == null || value === "") return "non disponible";
  if (typeof value === "number") {
    return value.toLocaleString("fr-FR", { maximumFractionDigits: 4 });
  }
  return String(value);
}

function formatMetric(value: number | string): string {
  if (typeof value === "string") return value;
  if (Number.isInteger(value)) return String(value);
  if (value > 0.9999 && value < 1) return String(value);
  return value.toFixed(4);
}

function Icon({ d, size = 20 }: { d: string; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

function readTheme(): "light" | "dark" {
  try {
    return localStorage.getItem("aml-theme") === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

function ThemeToggle({ dark, onToggle }: { dark: boolean; onToggle: (origin: DOMRect) => void }) {
  return (
    <button
      className={`tool-btn theme-btn${dark ? " is-dark" : ""}`}
      type="button"
      role="switch"
      aria-checked={dark}
      aria-label="Mode sombre"
      data-tip={dark ? "Mode clair" : "Mode sombre"}
      onClick={(event) => onToggle(event.currentTarget.getBoundingClientRect())}
    >
      <span className="theme-face">
        <svg className="theme-ico theme-sun" viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="12" cy="12" r="3.6" />
          <path d="M12 3v2.2M12 18.8V21M3 12h2.2M18.8 12H21M5.4 5.4l1.6 1.6M17 17l1.6 1.6M5.4 18.6 7 17M17 7l1.6-1.6" />
        </svg>
        <svg className="theme-ico theme-moon" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M20 14.2A7.6 7.6 0 1 1 9.8 4.2 6.2 6.2 0 0 0 20 14.2z" />
        </svg>
      </span>
    </button>
  );
}

const ICONS = {
  home: "M4 11.5 12 4l8 7.5V20a1 1 0 0 1-1 1h-5v-6H10v6H5a1 1 0 0 1-1-1z",
  alerts: "M5 4h14v16H5zM8 8h8M8 12h8M8 16h5",
  accounts: "M16 19v-1a4 4 0 0 0-8 0v1M12 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19 19v-1a3 3 0 0 0-2-2.8M16 5.2a3 3 0 0 1 0 5.6",
  journal: "M6 4h12v16H6zM9 8h6M9 12h6M9 16h4",
  cases: "M7 4h10v4H7zM5 8h14v12H5zM9 12h6M9 16h4",
  monitoring: "M4 19V5M4 19h16M8 15l3-4 3 2 4-6",
  model: "M12 3 4 7v5c0 5 3.5 8 8 9 4.5-1 8-4 8-9V7z",
  settings: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 3v2m0 14v2M3 12h2m14 0h2M5.6 5.6l1.4 1.4m10 10 1.4 1.4m0-12.8-1.4 1.4m-10 10-1.4 1.4",
  search: "M10 17a7 7 0 1 0 0-14 7 7 0 0 0 0 14zm5-2 6 6",
  chat: "M5 18V7a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H9zM8 9h8M8 12h5",
  bell: "M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20a2 2 0 0 0 4 0",
  moon: "M20 14.5A8 8 0 1 1 9.5 4 6.5 6.5 0 0 0 20 14.5z",
  sun: "M12 4V2m0 20v-2m8-8h2M2 12h2m13.7-5.7 1.4-1.4M4.9 19.1l1.4-1.4m0-11.4L4.9 4.9m14.2 14.2-1.4-1.4M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z",
};

function CountUp({ value, digits = 0 }: { value: number; digits?: number }) {
  const [shown, setShown] = useState(0);
  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) {
      setShown(value);
      return;
    }
    const started = performance.now();
    let frame = 0;
    const tick = (now: number) => {
      const progress = Math.min(1, (now - started) / 900);
      const eased = 1 - (1 - progress) ** 3;
      setShown(value * eased);
      if (progress < 1) frame = window.requestAnimationFrame(tick);
    };
    frame = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(frame);
  }, [value]);
  return <>{digits > 0 ? shown.toFixed(digits) : Math.round(shown).toLocaleString("fr-FR")}</>;
}

function ScoreChart({ scores, experimental = false }: { scores: number[]; experimental?: boolean }) {
  const width = 640;
  const height = 220;
  const points = scores.length ? scores : [0];
  const low = Math.min(...points);
  const high = Math.max(...points);
  const span = Math.max(experimental ? 0.02 : 0.02, high - low);
  const path = points
    .map((score, index) => {
      const x = points.length === 1 ? width / 2 : (index / (points.length - 1)) * (width - 24) + 12;
      const y = height - 36 - ((score - low) / span) * (height - 68);
      return `${index === 0 ? "M" : "L"} ${x} ${y}`;
    })
    .join(" ");
  const area = `${path} L ${width - 12} ${height - 28} L 12 ${height - 28} Z`;
  return (
    <svg className="chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Scores des alertes du jour">
      <defs>
        <linearGradient id="fade" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0%" stopColor="#7d9a86" stopOpacity="0.35" />
          <stop offset="100%" stopColor="#7d9a86" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path className="area" d={area} />
      <path className="line" d={path} />
      <text x="12" y="16">{formatChartValue(high, experimental)}</text>
      <text x="12" y={height - 8}>{formatChartValue(low, experimental)}</text>
    </svg>
  );
}

function Gauge({ value, label }: { value: number; label: string }) {
  const pct = Math.max(0, Math.min(1, value));
  const radius = 68;
  const circ = Math.PI * radius;
  return (
    <div className="gauge">
      <svg width="180" height="120" viewBox="0 0 180 120" aria-hidden="true">
        <path d="M22 100 A68 68 0 0 1 158 100" fill="none" stroke="var(--track)" strokeWidth="14" strokeLinecap="round" />
        <path
          d="M22 100 A68 68 0 0 1 158 100"
          fill="none"
          stroke="var(--sage)"
          strokeWidth="14"
          strokeLinecap="round"
          strokeDasharray={`${circ * pct} ${circ}`}
        />
      </svg>
      <strong><CountUp value={pct * 100} />%</strong>
      <span className="muted">{label}</span>
    </div>
  );
}

function StatusPill({ status }: { status: string }) {
  const tone = status === "in_investigation" ? "warn" : status === "closed" ? "closed" : "";
  return <span className={`pill ${tone}`}>{STATUS_LABEL[status] ?? status}</span>;
}

function ExplanationPanel({
  explanation,
  error,
  storedReasons,
}: {
  explanation: AlertExplanation | null;
  error: string;
  storedReasons: Reason[];
}) {
  if (error) {
    return (
      <section className="explain-block">
        <h3>Explication</h3>
        <p className="notice">{error}</p>
        <p className="muted">Affichage de secours des motifs enregistrés.</p>
        <ul>
          {storedReasons.map((reason, index) => (
            <li key={`${reason.feature ?? "motif"}-${index}`}>{reason.text ?? "Motif à vérifier"}</li>
          ))}
        </ul>
      </section>
    );
  }
  if (!explanation) {
    return <p className="muted">Chargement de l'explication…</p>;
  }
  const maxAbs = Math.max(1e-9, ...explanation.model.contributions.map((item) => Math.abs(item.shap)));
  return (
    <div className="explain-stack">
      <section className="explain-block">
        <h3>Faits observés</h3>
        <ul className="fact-list">
          <li>Transaction {explanation.facts.tx_id}</li>
          <li>Horodatage {formatFact(explanation.facts.timestamp)}</li>
          <li>Montant {formatFact(explanation.facts.amount_paid)}</li>
          <li>Format {formatFact(explanation.facts.payment_format)}</li>
          <li>Devise {formatFact(explanation.facts.currency_paid)}</li>
          <li>
            Émetteur {formatFact(explanation.facts.src_account)} · bénéficiaire {formatFact(explanation.facts.dst_account)}
          </li>
        </ul>
      </section>
      <section className="explain-block">
        <h3>Explication du modèle</h3>
        <p className="muted">{explanation.disclaimer}</p>
        {explanation.model.available ? (
          <>
            <p>
              Valeur de base {formatFact(explanation.model.base_value)} · somme des contributions{" "}
              {formatFact(explanation.model.sum_contributions)} · score brut reconstruit{" "}
              {formatFact(explanation.model.reconstructed_raw_score)}
            </p>
            <p className="muted">
              {explanation.model.n_positive} contribution(s) positive(s), {explanation.model.n_negative} négative(s).
              Méthode {explanation.model.method}. Calcul {formatFact(explanation.model.shap_ms)} ms
              {explanation.cached ? " · résultat déjà en cache" : ""}.
            </p>
            {explanation.model.reason ? <p className="muted">{explanation.model.reason}</p> : null}
            <div className="shap-list">
              {explanation.model.contributions.map((item) => (
                <div className="shap-row" key={item.feature}>
                  <div className="shap-meta">
                    <strong>{item.feature}</strong>
                    <span className="muted">valeur {formatFact(item.value)}</span>
                    <span className={item.direction === "negative" ? "shap-neg" : "shap-pos"}>
                      {item.direction === "negative" ? "diminue" : item.direction === "positive" ? "augmente" : "neutre"}{" "}
                      le score brut · {formatShap(item.shap)}
                    </span>
                  </div>
                  <div className="shap-track">
                    <span
                      className={`shap-bar ${item.direction}`}
                      style={{ width: `${Math.max(4, (Math.abs(item.shap) / maxAbs) * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </>
        ) : (
          <>
            <p className="notice">{explanation.model.fallback_message ?? "L'explication complète n'est pas disponible."}</p>
            {explanation.model.reason ? <p className="muted">{explanation.model.reason}</p> : null}
            <p className="muted">Motifs enregistrés, affichage de secours :</p>
            <ul>
              {(explanation.fallback_reasons.length ? explanation.fallback_reasons : storedReasons).map((reason, index) => (
                <li key={`${reason.feature ?? "motif"}-${index}`}>{reason.text ?? "Motif à vérifier"}</li>
              ))}
            </ul>
          </>
        )}
      </section>
      <section className="explain-block">
        <h3>Contexte historique</h3>
        <p className="muted">
          Uniquement les virements strictement antérieurs à {formatFact(explanation.history.cutoff)}. Aucune transaction
          postérieure n'est lue.
        </p>
        {explanation.history.available ? (
          <ul className="fact-list">
            <li>{explanation.history.n_prior_transfers ?? 0} virement(s) antérieur(s) sur le compte émetteur</li>
            <li>
              Sorties : {explanation.history.outgoing?.n ?? 0} · total {formatFact(explanation.history.outgoing?.total)} ·
              moyenne {formatFact(explanation.history.outgoing?.mean)}
            </li>
            <li>
              Entrées : {explanation.history.incoming?.n ?? 0} · total {formatFact(explanation.history.incoming?.total)} ·
              moyenne {formatFact(explanation.history.incoming?.mean)}
            </li>
            <li>Fréquence {formatFact(explanation.history.frequency_per_day)} virement(s) par jour</li>
            {explanation.history.evolution ? (
              <li>
                Évolution des montants sortants : moyenne récente {formatFact(explanation.history.evolution.recent_mean)}{" "}
                contre {formatFact(explanation.history.evolution.older_mean)} plus tôt
              </li>
            ) : (
              <li>Pas assez d'historique sortant pour mesurer une évolution.</li>
            )}
            {explanation.history.unusual_vs_history ? (
              <li>
                Montant actuel rapporté à la moyenne historique :{" "}
                {formatFact(explanation.history.unusual_vs_history.ratio_to_mean)}
              </li>
            ) : (
              <li>Écart au historique indisponible.</li>
            )}
          </ul>
        ) : (
          <p className="notice">{explanation.history.reason ?? "Le contexte historique n'est pas disponible."}</p>
        )}
      </section>
    </div>
  );
}

function maskAccount(accountId?: string, masked?: string): string {
  if (masked) return masked;
  if (!accountId) return "••••";
  return accountId.length <= 4 ? "••••" : `•••• ${accountId.slice(-4)}`;
}

function Fingerprint() {
  return (
    <svg className="fprint" viewBox="0 0 24 24" aria-hidden="true">
      <path pathLength={1} d="M12.1 3.4c4.6.1 8.2 3.8 8.2 8.3" />
      <path pathLength={1} d="M5.4 6.5c1.5-1.7 3.8-2.8 6.5-2.9" />
      <path pathLength={1} d="M3.8 11.6c.1-1.5.5-2.9 1.2-4.1" />
      <path pathLength={1} d="M6.8 18.2c-1.3-1.6-2-3.7-2-6 0-4.1 3.2-7.4 7.3-7.4 3.1 0 5.7 1.8 6.9 4.4" />
      <path pathLength={1} d="M18.8 12.1c0 2.2-.5 4.3-1.4 6.1" />
      <path pathLength={1} d="M9.4 20.1c-1.6-2.1-2.4-4.7-2.4-7.4 0-2.8 2.2-5 5-5s5 2.2 5 5c0 1.7-.3 3.3-.8 4.8" />
      <path pathLength={1} d="M14.6 19.2c-.5.9-1.1 1.7-1.8 2.4" />
      <path pathLength={1} d="M12.2 20.8c-1.7-2.6-2.6-5.5-2.6-8.6 0-1.3 1.1-2.4 2.4-2.4s2.4 1.1 2.4 2.4c0 2.8-.7 5.5-2.2 8.6" />
    </svg>
  );
}

function Contactless() {
  return (
    <svg className="wave" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M7.2 8.4c2.2 2.2 2.2 5 0 7.2" />
      <path d="M10.4 6.2c3.4 3.2 3.4 8.4 0 11.6" />
      <path d="M13.6 4c4.6 4.2 4.6 11.8 0 16" />
    </svg>
  );
}

function ShieldCheck() {
  return (
    <svg className="shield" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M12 3.2 5 5.8v5.4c0 4.2 2.8 7.2 7 8.6 4.2-1.4 7-4.4 7-8.6V5.8L12 3.2z" />
      <path d="m8.8 12.1 2.1 2.1 4.4-4.5" />
    </svg>
  );
}

function AlertStack({ alerts, onOpen, onQueue }: { alerts: Alert[]; onOpen: (id: number) => void; onQueue: () => void }) {
  const deck = alerts.slice(0, 3);
  const deckKey = deck.map((item) => item.alert_id).join("-");
  const [order, setOrder] = useState<number[]>([]);
  const [liftId, setLiftId] = useState<number | null>(null);

  useEffect(() => {
    setOrder(deck.map((item) => item.alert_id));
    setLiftId(null);
  }, [deckKey]);

  const ordered = order
    .map((id) => deck.find((item) => item.alert_id === id))
    .filter((item): item is Alert => Boolean(item));
  const front = ordered[0];

  function bringFront(id: number) {
    if (!order.length || order[0] === id || liftId != null) return;
    setLiftId(id);
    setOrder((current) => [id, ...current.filter((item) => item !== id)]);
    window.setTimeout(() => setLiftId(null), 900);
  }

  return (
    <article className="card dossiers">
      <div className="row">
        <h2>
          Dossiers <span className="muted">{deck.length} alertes</span>
        </h2>
        <button className="text-link" type="button" onClick={onQueue}>
          Toute la file
          <Icon d="M5 12h14M13 6l6 6-6 6" size={16} />
        </button>
      </div>
      {front ? (
        <div className="dossier-body">
          <div className="alert-stack" role="list" aria-label="Alertes — choisir un dossier pour le passer devant">
            {ordered.map((item, depth) => {
              const tone = deck.findIndex((entry) => entry.alert_id === item.alert_id);
              return (
                <button
                  key={item.alert_id}
                  type="button"
                  className={`alert-card tone-${tone} depth-${depth}${liftId === item.alert_id ? " is-lift" : ""}`}
                  style={{ zIndex: liftId === item.alert_id ? 6 : ordered.length - depth }}
                  aria-pressed={depth === 0}
                  aria-label={`Alerte ${item.alert_id}, ${maskAccount(item.account_id, item.account_masked)}`}
                  onClick={() => bringFront(item.alert_id)}
                >
                  <span className="alert-card__top">
                    <span>Alerte #{item.alert_id}</span>
                    <Contactless />
                  </span>
                  <span className="alert-card__chip" aria-hidden="true" />
                  <span className="alert-card__num">{maskAccount(item.account_id, item.account_masked)}</span>
                  <span className="alert-card__foot">
                    <span>
                      <small>Compte</small>
                      {maskAccount(item.account_id, item.account_masked)}
                    </span>
                    <span>
                      <small>Jour</small>
                      {item.scoring_date.slice(5)}
                    </span>
                    <span className="alert-card__mark" aria-hidden="true">
                      <i />
                      <i />
                    </span>
                  </span>
                </button>
              );
            })}
          </div>
          <div className="dossier-detail">
            <p className="muted">
              Alerte #{front.alert_id} · {maskAccount(front.account_id, front.account_masked)}
            </p>
            <strong>{formatRankingScore(front)}</strong>
            <p className="muted">
              {rankingCaption(front.ranking_method, front.ranking_label)} · {STATUS_LABEL[front.status] ?? front.status} · {front.scoring_date}
            </p>
            <button className="dossier-go" type="button" onClick={() => onOpen(front.alert_id)}>
              <Icon d="M5 12h14M13 6l6 6-6 6" size={16} />
              Examiner l'alerte
            </button>
          </div>
        </div>
      ) : (
        <p className="muted">Aucune alerte à empiler.</p>
      )}
    </article>
  );
}

function useCompactLayout(): boolean {
  const [compact, setCompact] = useState(() => window.matchMedia("(max-width: 1100px)").matches);
  useEffect(() => {
    const media = window.matchMedia("(max-width: 1100px)");
    const onChange = () => setCompact(media.matches);
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);
  return compact;
}

export default function App() {
  const compact = useCompactLayout();
  const [session, setSession] = useState<SessionUser | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    getMe()
      .then(setSession)
      .catch(() => setSession(null))
      .finally(() => setReady(true));
  }, []);
  async function leaveConsole() {
    try {
      await logout();
    } catch {
      /* La session locale est tout de même fermée. */
    }
    clearCompactSession();
    setSession(null);
  }
  if (!ready) {
    return <p className="muted">Vérification de la session…</p>;
  }
  if (!session) {
    return <CompactGate showIntro={compact} onEnter={setSession} />;
  }
  return <DesktopApp session={session} onLeave={leaveConsole} />;
}

function DesktopApp({ session, onLeave }: { session: SessionUser; onLeave: () => void }) {
  const [view, setView] = useState<View>(session.role === "admin" ? "admin" : "home");
  const [theme, setTheme] = useState<"light" | "dark">(readTheme);
  const [query, setQuery] = useState("");
  const [overview, setOverview] = useState<Overview | null>(null);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [chartScores, setChartScores] = useState<number[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [status, setStatus] = useState("");
  const [accounts, setAccounts] = useState<AccountSummary[]>([]);
  const [selectedAccount, setSelectedAccount] = useState("");
  const [history, setHistory] = useState<Alert[]>([]);
  const [reports, setReports] = useState<DriftReport[]>([]);
  const [model, setModel] = useState<ModelInfo | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [detail, setDetail] = useState<(Alert & { history: Alert[]; decisions: Decision[]; case: CaseFile | null }) | null>(null);
  const [graph, setGraph] = useState<AlertGraph | null>(null);
  const [graphError, setGraphError] = useState("");
  const [network, setNetwork] = useState<AlertNetwork | null>(null);
  const [networkError, setNetworkError] = useState("");
  const [lookback, setLookback] = useState<NetworkLookback>("72h");
  const [explanation, setExplanation] = useState<AlertExplanation | null>(null);
  const [explanationError, setExplanationError] = useState("");
  const [report, setReport] = useState<InvestigationReport | null>(null);
  const [cases, setCases] = useState<CaseFile[]>([]);
  const [selectedCase, setSelectedCase] = useState<number | null>(null);
  const analyst = session.username;
  const [adminUsers, setAdminUsers] = useState<AdminUser[]>([]);
  const [auditItems, setAuditItems] = useState<AuditEvent[]>([]);
  const [sessionHours, setSessionHoursState] = useState("8");
  const [newUser, setNewUser] = useState({ username: "", password: "", role: "analyst" });
  const [decision, setDecision] = useState("needs_investigation");
  const [comment, setComment] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [health, setHealth] = useState("loading");
  const [shownView, setShownView] = useState<View>(session.role === "admin" ? "admin" : "home");
  const [pagePhase, setPagePhase] = useState<"in" | "out">("in");
  const [panel, setPanel] = useState<"messages" | "notifications" | null>(null);
  const [inbox, setInbox] = useState<Alert[]>([]);
  const railRef = useRef<HTMLElement>(null);
  const pillRef = useRef<HTMLSpanElement>(null);
  const clipRef = useRef({ top: 14, bottom: 62, height: 778 });
  const pageSize = 12;

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem("aml-theme", theme);
    } catch {
      /* Le thème reste en mémoire si le stockage est indisponible. */
    }
  }, [theme]);

  useEffect(() => {
    if (view === shownView) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) {
      setShownView(view);
      setPagePhase("in");
      return;
    }
    setPagePhase("out");
    const timer = window.setTimeout(() => {
      setShownView(view);
      setPagePhase("in");
    }, 280);
    return () => window.clearTimeout(timer);
  }, [view, shownView]);

  useLayoutEffect(() => {
    const rail = railRef.current;
    const pill = pillRef.current;
    const active = rail?.querySelector<HTMLElement>("[aria-current='page']");
    if (!rail || !pill || !active) return;

    const railBox = rail.getBoundingClientRect();
    const activeBox = active.getBoundingClientRect();
    const next = {
      top: activeBox.top - railBox.top,
      bottom: activeBox.bottom - railBox.top,
      height: railBox.height,
    };
    const paint = (top: number, bottom: number, height: number) => {
      pill.style.clipPath = `inset(${top}px 12px ${Math.max(0, height - bottom)}px round 24px)`;
    };
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const from = clipRef.current;
    if (reduce || (from.top === next.top && from.bottom === next.bottom)) {
      paint(next.top, next.bottom, next.height);
      clipRef.current = next;
      return;
    }

    const goingDown = next.top > from.top;
    const started = performance.now();
    const duration = 520;
    let frame = 0;
    const tick = (now: number) => {
      const progress = Math.min(1, (now - started) / duration);
      const stretch = Math.min(1, progress / 0.42);
      const settle = Math.max(0, (progress - 0.42) / 0.58);
      const ease = (value: number) => 1 - (1 - value) ** 3;
      let top = from.top;
      let bottom = from.bottom;
      if (goingDown) {
        bottom = from.bottom + (next.bottom - from.bottom) * ease(stretch);
        if (progress > 0.42) top = from.top + (next.top - from.top) * ease(settle);
      } else {
        top = from.top + (next.top - from.top) * ease(stretch);
        if (progress > 0.42) bottom = from.bottom + (next.bottom - from.bottom) * ease(settle);
      }
      paint(top, bottom, next.height);
      clipRef.current = { top, bottom, height: next.height };
      if (progress < 1) frame = window.requestAnimationFrame(tick);
      else clipRef.current = next;
    };
    frame = window.requestAnimationFrame(tick);
    const onResize = () => {
      const box = rail.getBoundingClientRect();
      const current = active.getBoundingClientRect();
      const resized = {
        top: current.top - box.top,
        bottom: current.bottom - box.top,
        height: box.height,
      };
      paint(resized.top, resized.bottom, resized.height);
      clipRef.current = resized;
    };
    window.addEventListener("resize", onResize);
    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener("resize", onResize);
    };
  }, [view]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        document.getElementById("global-search")?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    let alive = true;
    const load = () => {
      getHealth()
        .then((payload) => {
          if (alive) setHealth(payload.status === "ok" ? "ok" : "down");
        })
        .catch(() => {
          if (alive) setHealth("down");
        });
      if (session.role !== "admin") {
        getOverview()
          .then((payload) => {
            if (alive) setOverview(payload);
          })
          .catch((err: Error) => {
            if (alive) setError(err.message);
          });
      }
    };
    load();
    const timer = window.setInterval(load, 8000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [session.role]);

  useEffect(() => {
    if (session.role === "admin") return;
    const day = overview?.days[overview.days.length - 1];
    const params = new URLSearchParams({ limit: "24", offset: "0", min_score: "0" });
    if (day) params.set("day", day);
    getAlerts(params)
      .then((payload) => setChartScores(payload.items.map((item) => rankingScore(item))))
      .catch(() => undefined);
  }, [overview, session.role]);

  useEffect(() => {
    if (session.role === "admin") return;
    let alive = true;
    setError("");
    const load = async () => {
      try {
        if (view === "alerts" || view === "journal" || view === "home") {
          const params = new URLSearchParams({
            limit: String(view === "home" ? 5 : pageSize),
            offset: String(view === "home" ? 0 : page * pageSize),
            min_score: "0",
          });
          if (status && view === "alerts") params.set("status", status);
          if (view === "journal") params.set("status", "in_investigation");
          const payload = await getAlerts(params);
          if (!alive) return;
          setAlerts(payload.items);
          setTotal(payload.total);
        }
        if (view === "accounts") {
          const payload = await getAccounts();
          if (!alive) return;
          setAccounts(payload.items);
          setSelectedAccount((current) => current || payload.items[0]?.account_id || "");
        }
        if (view === "monitoring") {
          const payload = await getDrift();
          if (alive) setReports(payload.items);
        }
        if (view === "model") {
          const payload = await getModel();
          if (alive) setModel(payload);
        }
        if (view === "cases") {
          const payload = await getCases();
          if (!alive) return;
          setCases(payload.items);
          setSelectedCase((current) => current ?? payload.items[0]?.case_id ?? null);
        }
      } catch (err) {
        if (alive) setError(err instanceof Error ? err.message : "Chargement impossible.");
      }
    };
    void load();
    return () => {
      alive = false;
    };
  }, [view, page, status, session.role]);

  useEffect(() => {
    if (session.role !== "admin" || view !== "admin") return;
    Promise.all([getAdminUsers(), getAuditLog(), getSecuritySettings()])
      .then(([users, audit, settings]) => {
        setAdminUsers(users.items);
        setAuditItems(audit.items);
        setSessionHoursState(settings.session_hours);
      })
      .catch((err: Error) => setError(err.message));
  }, [session.role, view]);

  useEffect(() => {
    if (!selectedAccount) return;
    getAccount(selectedAccount)
      .then((payload) => setHistory(payload.items))
      .catch((err: Error) => setError(err.message));
  }, [selectedAccount]);

  useEffect(() => {
    if (selected == null) {
      setDetail(null);
      setGraph(null);
      setGraphError("");
      setNetwork(null);
      setNetworkError("");
      setLookback("72h");
      setExplanation(null);
      setExplanationError("");
      setReport(null);
      return;
    }
    setError("");
    setLookback("72h");
    getAlert(selected)
      .then(setDetail)
      .catch((err: Error) => setError(err.message));
    setExplanation(null);
    setExplanationError("");
    setReport(null);
    getAlertExplanation(selected)
      .then(setExplanation)
      .catch((err: Error) => setExplanationError(err.message));
  }, [selected]);

  useEffect(() => {
    if (selected == null) return;
    setGraph(null);
    setGraphError("");
    setNetwork(null);
    setNetworkError("");
    getAlertNetwork(selected, lookback)
      .then((payload) => {
        setNetwork(payload);
        setGraph(payload.graph);
      })
      .catch((err: Error) => {
        setNetworkError(err.message);
        getAlertGraph(selected, lookback)
          .then(setGraph)
          .catch((graphErr: Error) => setGraphError(graphErr.message));
      });
  }, [selected, lookback]);

  const run = overview?.daily_runs[0];
  const visibleAlerts = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return alerts;
    return alerts.filter((item) =>
      `${item.alert_id} ${item.tx_id} ${item.account_id ?? ""} ${item.account_masked ?? ""}`.toLowerCase().includes(needle),
    );
  }, [alerts, query]);
  const visibleAccounts = accounts.filter((item) =>
    `${item.account_id} ${item.account_masked ?? ""}`.toLowerCase().includes(query.trim().toLowerCase()),
  );
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const reviewed = (overview?.counts.in_investigation ?? 0) + (overview?.counts.closed ?? 0);
  const reviewShare = overview?.n_alerts ? reviewed / overview.n_alerts : 0;
  const reviewLabel = `${reviewed} ${reviewed > 1 ? "alertes déjà examinées" : "alerte déjà examinée"} sur ${overview?.n_alerts ?? 0}`;

  async function onSave(event: FormEvent) {
    event.preventDefault();
    if (!detail) return;
    try {
      await saveDecision(detail.alert_id, { analyst_id: analyst, decision, comment });
      setDetail(await getAlert(detail.alert_id));
      setNotice("Décision enregistrée. Le journal n'est jamais modifié.");
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Décision refusée.");
    }
  }

  async function onRescore() {
    if (!detail) return;
    try {
      const payload = await rescore(detail.alert_id);
      setNotice(
        payload.raw_score != null
          ? `Score historique recalculé : ${String(payload.risk_score)} · score brut : ${String(payload.raw_score)}`
          : `Score recalculé : ${String(payload.risk_score)}`,
      );
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Re-score indisponible.");
    }
  }

  async function onOpenCase() {
    if (!detail) return;
    try {
      const created = await createCase({ analyst_id: analyst, alert_id: detail.alert_id });
      setDetail({ ...detail, case: created });
      setSelectedCase(created.case_id);
      setNotice(`Dossier #${created.case_id} ouvert.`);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Dossier indisponible.");
    }
  }

  async function onReport() {
    if (!detail) return;
    try {
      setReport(await getAlertReport(detail.alert_id));
      setNotice("Rapport d'investigation généré.");
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Rapport indisponible.");
    }
  }

  async function onDownloadReport() {
    if (!detail) return;
    try {
      const html = await getAlertReportHtml(detail.alert_id);
      const blob = new Blob([html], { type: "text/html;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `rapport-alerte-${detail.alert_id}.html`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Téléchargement du rapport impossible.");
    }
  }

  async function onCaseAction(action: string) {
    if (selectedCase == null) return;
    try {
      const updated = await addCaseEvent(selectedCase, { analyst_id: analyst, action, detail: comment });
      setCases((current) => current.map((item) => (item.case_id === updated.case_id ? updated : item)));
      setNotice(`Dossier #${updated.case_id} : ${CASE_LABEL[updated.status] ?? updated.status}.`);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Action de dossier refusée.");
    }
  }

  const titles: Record<View, [string, string]> = {
    home: [`Bonjour, ${session.username}`, "Voici l'état de la cellule conformité aujourd'hui."],
    alerts: ["File d'alertes", "Examinez les virements à risque et documentez vos décisions."],
    accounts: ["Comptes", "Retrouvez les comptes émetteurs déjà signalés."],
    journal: ["Journal", "Les alertes déjà prises en charge restent en ajout seul."],
    cases: ["Dossiers", "Suivez l'examen d'une alerte, de l'ouverture à la clôture."],
    monitoring: ["Surveillance", "Suivez la dérive avant de recommander un réentraînement."],
    model: ["Modèle", "Version servie et métriques mesurées, sans relire le test."],
    admin: ["Administration", "Utilisateurs, rôles, journaux d'audit et paramètres de session."],
  };
  const activeCase = cases.find((item) => item.case_id === selectedCase) ?? null;

  return (
    <div className="shell">
      <p className="caution" role="note">
        Ces alertes sont des signaux statistiques à vérifier, pas des preuves d'irrégularité. Toute décision relève de l'analyste.
        {" "}
        {rankingCaption(overview?.ranking_method, overview?.ranking_label)}. Le score de classement sert à ordonner les alertes ; il n'est pas une probabilité.
      </p>
      <header className="top">
        <div className="brand">
          <div className="mark" aria-hidden="true">
            <Icon d={ICONS.model} size={34} />
          </div>
          <div key={view} className="title-swap">
            <h1>{titles[view][0]}</h1>
            <p>{titles[view][1]}</p>
          </div>
        </div>
        <div className="tools">
          <label className="search">
            <input id="global-search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Rechercher alertes, comptes…" />
            <kbd>⌘K</kbd>
            <button className="search-go" type="button" aria-label="Rechercher" onClick={() => document.getElementById("global-search")?.focus()}>
              <Icon d={ICONS.search} />
            </button>
          </label>
          <button
            className="tool-btn"
            type="button"
            aria-label={`Messages, ${overview?.counts.in_investigation ?? 0} en investigation`}
            onClick={() => {
              setPanel((value) => (value === "messages" ? null : "messages"));
              const params = new URLSearchParams({ limit: "8", offset: "0", min_score: "0", status: "in_investigation" });
              getAlerts(params).then((payload) => setInbox(payload.items)).catch(() => setInbox([]));
            }}
          >
            <Icon d={ICONS.chat} size={22} />
            {(overview?.counts.in_investigation ?? 0) > 0 ? <i className="dot" /> : null}
          </button>
          <button
            className="tool-btn"
            type="button"
            aria-label={`Notifications, ${overview?.counts.open ?? 0} alertes ouvertes`}
            onClick={() => setPanel((value) => (value === "notifications" ? null : "notifications"))}
          >
            <Icon d={ICONS.bell} size={22} />
            {(overview?.counts.open ?? 0) > 0 || overview?.latest_drift?.status === "retrain_recommended" ? <i className="dot" /> : null}
          </button>
          <button className="logout-btn" type="button" onClick={onLeave}>
            Déconnexion
          </button>
          <ThemeToggle
            dark={theme === "dark"}
            onToggle={(origin) => {
              const next = theme === "light" ? "dark" : "light";
              const apply = () => {
                document.documentElement.dataset.theme = next;
                setTheme(next);
              };
              const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
              const start = document.startViewTransition?.bind(document);
              if (reduce || !start) {
                apply();
                return;
              }
              const x = origin.left + origin.width / 2;
              const y = origin.top + origin.height / 2;
              const radius = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));
              const transition = start(() => {
                flushSync(apply);
              });
              transition.ready.then(() => {
                document.documentElement.animate(
                  {
                    clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`],
                  },
                  {
                    duration: 1200,
                    easing: "cubic-bezier(0.4, 0, 0.2, 1)",
                    pseudoElement: "::view-transition-new(root)",
                  },
                );
              });
            }}
          />
          {panel === "messages" ? (
            <div className="tool-pop">
              <strong>Investigations</strong>
              {inbox.length === 0 ? <p className="muted">Aucune alerte en investigation.</p> : null}
              {inbox.map((item) => (
                <button key={item.alert_id} type="button" onClick={() => { setSelected(item.alert_id); setPanel(null); }}>
                  #{item.alert_id} · {maskAccount(item.account_id, item.account_masked)}
                </button>
              ))}
              <button className="ghost" type="button" onClick={() => { setView("journal"); setPanel(null); }}>
                Ouvrir le journal
              </button>
            </div>
          ) : null}
          {panel === "notifications" ? (
            <div className="tool-pop">
              <strong>Notifications</strong>
              <p>{overview?.counts.open ?? 0} alertes à traiter</p>
              <p className="muted">
                Dérive : {overview?.latest_drift ? (DRIFT_LABEL[overview.latest_drift.status] ?? overview.latest_drift.status) : "aucune"}
              </p>
              <button className="ghost" type="button" onClick={() => { setView("alerts"); setStatus("open"); setPanel(null); }}>
                Voir les alertes ouvertes
              </button>
            </div>
          ) : null}
        </div>
      </header>
      <nav className="rail" aria-label="Navigation principale" ref={railRef}>
        <div className="rail-col">
          {(
            [
              ["home", "Tableau", ICONS.home],
              ["alerts", "Alertes", ICONS.alerts],
              ["monitoring", "Dérive", ICONS.monitoring],
              ["accounts", "Comptes", ICONS.accounts],
              ["journal", "Journal", ICONS.journal],
              ["cases", "Dossiers", ICONS.cases],
            ] as const
          ).map(([key, label, icon]) => (
            <button key={key} className={view === key ? "active" : ""} aria-label={label} title={label} aria-current={view === key ? "page" : undefined} onClick={() => { setView(key); setPage(0); }}>
              <Icon d={icon} />
            </button>
          ))}
        </div>
        <div className="spacer" />
        <div className="rail-foot">
          {session.role === "admin" ? (
            <button className={view === "admin" ? "active" : ""} aria-label="Administration" title="Administration" aria-current={view === "admin" ? "page" : undefined} onClick={() => { setView("admin"); setPage(0); }}>
              <Icon d={ICONS.settings} />
            </button>
          ) : (
            <button className={view === "model" ? "active" : ""} aria-label="Modèle" title="Modèle" aria-current={view === "model" ? "page" : undefined} onClick={() => { setView("model"); setPage(0); }}>
              <Icon d={ICONS.settings} />
            </button>
          )}
          <button className="avatar" type="button" aria-label={`${analyst} — compte`} title={health === "ok" ? "Service en ligne" : "Service injoignable"}>
            AN
          </button>
        </div>
        <span className="rail-pill" ref={pillRef} aria-hidden="true">
          <span className="rail-col">
            {(
              [
                ["home", ICONS.home],
                ["alerts", ICONS.alerts],
                ["monitoring", ICONS.monitoring],
                ["accounts", ICONS.accounts],
                ["journal", ICONS.journal],
                ["cases", ICONS.cases],
              ] as const
            ).map(([key, icon]) => (
              <span key={key} className="rail-ico">
                <Icon d={icon} />
              </span>
            ))}
          </span>
          <span className="spacer" />
          <span className="rail-foot">
            <span className="rail-ico">
              <Icon d={ICONS.settings} />
            </span>
            <span className="avatar-slot" />
          </span>
        </span>
      </nav>
      <div className={`stage page-${pagePhase}`} key={shownView}>
        {error ? <p className="notice">{error}</p> : null}

        {shownView === "home" ? (
          <>
            <section className="grid-home">
              <article className="card">
                <div className="row">
                  <h2>Scores des alertes</h2>
                  <span className="muted">
                    {rankingCaption(overview?.ranking_method, overview?.ranking_label)} · {run?.scoring_date ?? "aucun jour"}
                  </span>
                </div>
                <ScoreChart scores={chartScores} experimental={overview?.ranking_method === "raw_score"} />
              </article>
              <article className="card">
                <h2>Revue humaine</h2>
                <Gauge value={reviewShare} label={reviewLabel} />
              </article>
            </section>
            <section className="kpis">
              <article className="card kpi">
                <span className="muted">Virements notés</span>
                <strong><CountUp value={run?.n_scored ?? 0} /></strong>
              </article>
              <article className="card kpi">
                <span className="muted">Au-dessus du seuil</span>
                <strong><CountUp value={run?.n_above_threshold ?? 0} /></strong>
                <div className="bars" aria-hidden="true">
                  {chartScores.slice(0, 8).map((score, index) => {
                    const peak = Math.max(...chartScores.slice(0, 8), 0.0001);
                    const floor = Math.min(...chartScores.slice(0, 8), 0);
                    const span = Math.max(peak - floor, 0.0001);
                    return <i key={index} style={{ height: `${Math.max(12, ((score - floor) / span) * 42)}px` }} />;
                  })}
                </div>
              </article>
              <article className="card kpi">
                <span className="muted">Alertes retenues</span>
                <strong><CountUp value={run?.n_alerts ?? overview?.n_alerts ?? 0} /></strong>
                <p className="muted">{run?.n_overflow ?? 0} au-delà du plafond</p>
              </article>
              <article className="card kpi">
                <span className="muted">Dérive</span>
                <strong>{overview?.latest_drift ? (DRIFT_LABEL[overview.latest_drift.status] ?? overview.latest_drift.status) : "aucune"}</strong>
              </article>
            </section>
            <section className="bottom">
              <AlertStack alerts={visibleAlerts} onOpen={setSelected} onQueue={() => setView("alerts")} />
              <article className="card">
                <div className="row">
                  <h2>Alertes récentes</h2>
                  <button className="ghost" type="button" onClick={() => setView("alerts")}>
                    Tout voir
                  </button>
                </div>
                <div className="list">
                  {visibleAlerts.map((item) => (
                    <button key={item.alert_id} className="item" onClick={() => setSelected(item.alert_id)}>
                      <b />
                      <span>
                        #{item.alert_id} · {maskAccount(item.account_id, item.account_masked)}
                        <br />
                        <span className="muted">
                          {item.scoring_date} · {formatRankingScore(item)}
                        </span>
                      </span>
                      <StatusPill status={item.status} />
                    </button>
                  ))}
                </div>
              </article>
              <article className="card safe">
                <h2>Revue obligatoire</h2>
                <Fingerprint />
                <p className="safe-text">
                  Aucune décision automatique.
                  <br />
                  Dernier jour <b>{run?.scoring_date ?? "indisponible"}</b>.
                </p>
                <button className="safe-btn" type="button" onClick={() => setView("monitoring")}>
                  <ShieldCheck />
                  Lancer un contrôle
                </button>
                <button className="text-link" type="button" onClick={() => setView("model")}>
                  Voir le modèle
                  <Icon d="M5 12h14M13 6l6 6-6 6" size={16} />
                </button>
              </article>
            </section>
          </>
        ) : null}

        {shownView === "alerts" || shownView === "journal" ? (
          <article className="card">
            <div className="filters">
              {shownView === "alerts" ? (
                <select value={status} onChange={(event) => { setStatus(event.target.value); setPage(0); }}>
                  <option value="">Tous les états</option>
                  <option value="open">À traiter</option>
                  <option value="in_investigation">En investigation</option>
                  <option value="closed">Clôturées</option>
                </select>
              ) : null}
              <span className="muted">{rankingCaption(overview?.ranking_method, overview?.ranking_label)}</span>
            </div>
            <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Alerte</th>
                  <th>Compte</th>
                  <th>Jour</th>
                  <th>Score de classement</th>
                  <th>État</th>
                </tr>
              </thead>
              <tbody>
                {visibleAlerts.map((item) => (
                  <tr key={item.alert_id}>
                    <td>
                      <button type="button" onClick={() => setSelected(item.alert_id)}>
                        #{item.alert_id}
                      </button>
                    </td>
                    <td>{maskAccount(item.account_id, item.account_masked)}</td>
                    <td>{item.scoring_date}</td>
                    <td>{formatRankingScore(item)}</td>
                    <td>
                      <StatusPill status={item.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
            {visibleAlerts.length === 0 ? <p className="muted">Aucune alerte à afficher.</p> : null}
            <div className="pager">
              <button type="button" disabled={page === 0} onClick={() => setPage((value) => value - 1)}>
                Précédent
              </button>
              <span className="muted">
                Page {page + 1} / {pages}
              </span>
              <button type="button" disabled={page + 1 >= pages} onClick={() => setPage((value) => value + 1)}>
                Suivant
              </button>
            </div>
          </article>
        ) : null}

        {shownView === "accounts" ? (
          <section className="split">
            <article className="card">
              <h2>Comptes émetteurs</h2>
              {visibleAccounts.map((item) => (
                <button
                  key={item.account_id}
                  className={`account ${item.account_id === selectedAccount ? "active" : ""}`}
                  onClick={() => {
                    setSelectedAccount(item.account_id);
                    if (window.matchMedia("(max-width: 1100px)").matches) {
                      requestAnimationFrame(() => {
                        document.getElementById("account-history")?.scrollIntoView({ behavior: "smooth", block: "start" });
                      });
                    }
                  }}
                >
                  <strong>{maskAccount(item.account_id, item.account_masked)}</strong>
                  <div className="muted">
                    {item.n_alerts} {item.n_alerts > 1 ? "alertes" : "alerte"} · max {formatScore(item.max_score)}
                  </div>
                </button>
              ))}
            </article>
            <article className="card" id="account-history">
              <h2>{selectedAccount ? maskAccount(selectedAccount) : "Compte"}</h2>
              {history.map((item) => (
                <button key={item.alert_id} className="item" onClick={() => setSelected(item.alert_id)}>
                  <b />
                  <span>
                    Alerte #{item.alert_id}
                    <br />
                    <span className="muted">{item.scoring_date}</span>
                  </span>
                  <span>{formatRankingScore(item)}</span>
                </button>
              ))}
            </article>
          </section>
        ) : null}

        {shownView === "cases" ? (
          <section className="split">
            <article className="card">
              <h2>Dossiers</h2>
              {cases.length === 0 ? <p className="muted">Aucun dossier ouvert. Ouvrez-en un depuis une alerte.</p> : null}
              {cases.map((item) => (
                <button
                  key={item.case_id}
                  className={`account ${item.case_id === selectedCase ? "active" : ""}`}
                  type="button"
                  onClick={() => setSelectedCase(item.case_id)}
                >
                  <strong>#{item.case_id} · {item.title}</strong>
                  <div className="muted">
                    {CASE_LABEL[item.status] ?? item.status} · {item.analyst_id ?? "non assigné"}
                  </div>
                </button>
              ))}
            </article>
            <article className="card">
              <h2>{activeCase ? `Dossier #${activeCase.case_id}` : "Dossier"}</h2>
              {activeCase ? (
                <>
                  <p>{activeCase.title}</p>
                  <p className="muted">
                    {CASE_LABEL[activeCase.status] ?? activeCase.status}
                    {activeCase.analyst_id ? ` · ${activeCase.analyst_id}` : ""}
                  </p>
                  <div className="case-actions">
                    <button className="ghost" type="button" onClick={() => void onCaseAction("assign")}>M'assigner</button>
                    <button className="ghost" type="button" onClick={() => void onCaseAction("start")}>Commencer</button>
                    <button className="ghost" type="button" onClick={() => void onCaseAction("escalate")}>Escalader</button>
                    <button className="ghost" type="button" onClick={() => void onCaseAction("close")}>Clôturer</button>
                  </div>
                  <ol>
                    {activeCase.events.map((event) => (
                      <li key={event.event_id}>
                        {event.created_at} · {event.analyst_id} · {CASE_ACTION_LABEL[event.action] ?? event.action}
                        {event.detail ? ` · ${event.detail}` : ""}
                      </li>
                    ))}
                  </ol>
                  {activeCase.alert_ids.map((alertId) => (
                    <button key={alertId} className="ghost" type="button" onClick={() => setSelected(alertId)}>
                      Ouvrir l'alerte #{alertId}
                    </button>
                  ))}
                </>
              ) : (
                <p className="muted">Sélectionnez un dossier.</p>
              )}
              {notice ? <p className="notice">{notice}</p> : null}
            </article>
          </section>
        ) : null}

        {shownView === "monitoring" ? (
          <article className="card">
            <h2>{reports[0] ? (DRIFT_LABEL[reports[0].status] ?? reports[0].status) : "Aucun rapport"}</h2>
            {reports[0] ? <p className="muted">Part de variables en dérive : {reports[0].drift_share.toFixed(2)}</p> : null}
            <ScoreChart scores={reports.map((item) => item.drift_share).reverse()} />
            <div className="list">
              {reports.map((item) => (
                <div key={item.report_id} className="row">
                  <span>
                    {item.report_date} · {DRIFT_LABEL[item.status] ?? item.status}
                  </span>
                  <strong>{item.drift_share.toFixed(2)}</strong>
                </div>
              ))}
            </div>
          </article>
        ) : null}

        {shownView === "admin" ? (
          <section className="split">
            <article className="card">
              <h2>Utilisateurs</h2>
              {adminUsers.map((item) => (
                <p key={item.username}>
                  {item.username} · {item.role} · {item.active ? "actif" : "inactif"}
                </p>
              ))}
              <form
                onSubmit={(event) => {
                  event.preventDefault();
                  void createAdminUser(newUser)
                    .then(() => getAdminUsers())
                    .then((payload) => {
                      setAdminUsers(payload.items);
                      setNotice("Utilisateur créé.");
                    })
                    .catch((err: Error) => setNotice(err.message));
                }}
              >
                <label>
                  Identifiant
                  <input value={newUser.username} onChange={(event) => setNewUser({ ...newUser, username: event.target.value })} />
                </label>
                <label>
                  Mot de passe
                  <input type="password" value={newUser.password} onChange={(event) => setNewUser({ ...newUser, password: event.target.value })} />
                </label>
                <label>
                  Rôle
                  <select value={newUser.role} onChange={(event) => setNewUser({ ...newUser, role: event.target.value })}>
                    <option value="analyst">Analyste</option>
                    <option value="supervisor">Superviseur</option>
                    <option value="admin">Administrateur</option>
                  </select>
                </label>
                <button className="primary" type="submit">
                  Créer
                </button>
              </form>
              <h2>Session</h2>
              <label>
                Durée en heures
                <input value={sessionHours} onChange={(event) => setSessionHoursState(event.target.value)} />
              </label>
              <button
                className="ghost"
                type="button"
                onClick={() => {
                  void setSessionHours(sessionHours)
                    .then((payload) => {
                      setSessionHoursState(payload.session_hours);
                      setNotice("Paramètre de session enregistré.");
                    })
                    .catch((err: Error) => setNotice(err.message));
                }}
              >
                Enregistrer
              </button>
              {notice ? <p className="notice">{notice}</p> : null}
            </article>
            <article className="card">
              <h2>Journal d'audit</h2>
              {auditItems.length === 0 ? <p className="muted">Aucun événement.</p> : null}
              <ol>
                {auditItems.map((item) => (
                  <li key={item.event_id}>
                    {item.created_at} · {item.actor} · {item.action} · {item.result}
                    {item.resource_type ? ` · ${item.resource_type}` : ""}
                    {item.resource_id ? ` #${item.resource_id}` : ""}
                  </li>
                ))}
              </ol>
            </article>
          </section>
        ) : null}

        {shownView === "model" && model ? (
          <article className="card">
            <div className="kpis">
              <div>
                <span className="muted">Version</span>
                <strong>
                  {model.model_version ?? "indisponible"}
                  {model.model_type ? ` · ${model.model_type}` : ""}
                </strong>
              </div>
              <div>
                <span className="muted">Seuil</span>
                <strong>{model.threshold == null ? "—" : formatMetric(model.threshold)}</strong>
              </div>
              <div>
                <span className="muted">Commit</span>
                <strong>{model.git_commit ?? "—"}</strong>
              </div>
            </div>
            <div className="list">
              {Object.entries(model.metrics).map(([key, value]) => (
                <div key={key} className="row">
                  <span>{METRIC_LABEL[key] ?? key}</span>
                  <strong>{formatMetric(value)}</strong>
                </div>
              ))}
            </div>
          </article>
        ) : null}
      </div>

      {detail ? (
        <div className="overlay" onClick={() => setSelected(null)}>
          <div className="detail" onClick={(event) => event.stopPropagation()}>
            <div className="row">
              <h2>Alerte #{detail.alert_id}</h2>
              <button className="ghost" type="button" onClick={() => setSelected(null)}>
                Fermer
              </button>
            </div>
            <p>
              Transaction {detail.tx_id} · compte {detail.account_id} · {detail.scoring_date}
            </p>
            <p>
              {rankingCaption(detail.ranking_method, detail.ranking_label)} · score de classement {formatRankingScore(detail)}
              {" · "}modèle {detail.model_version} · <StatusPill status={detail.status} />
            </p>
            <div className="score-strip">
              <p>
                <strong>Score historique</strong> {formatScore(detail.risk_score)}
                <span className="muted"> · risk_score, issu de predict_proba. Ce n'est pas une probabilité calibrée.</span>
              </p>
              <p>
                <strong>Score brut</strong>{" "}
                {detail.raw_score != null ? formatChartValue(detail.raw_score, true) : "non disponible"}
                <span className="muted"> · raw_score du modèle, avant la sigmoïde.</span>
              </p>
            </div>
            <ExplanationPanel
              explanation={explanation}
              error={explanationError}
              storedReasons={detail.reasons}
            />
            <h3>Voisinage</h3>
            <div className="lookback-bar">
              <span className="muted">Fenêtre d'enquête, bornée à l'instant de l'alerte</span>
              {(["6h", "24h", "72h"] as NetworkLookback[]).map((value) => (
                <button
                  key={value}
                  className={lookback === value ? "primary" : "ghost"}
                  type="button"
                  onClick={() => setLookback(value)}
                >
                  {value}
                </button>
              ))}
            </div>
            {graph ? (
              <GraphView graph={graph} network={network} />
            ) : (
              <p className="muted">{graphError || networkError || "Chargement du voisinage…"}</p>
            )}
            {network ? <NetworkPanel network={network} /> : networkError ? <p className="muted">{networkError}</p> : null}
            <div className="case-actions">
              <button className="ghost" type="button" onClick={onRescore}>
                Re-scorer
              </button>
              <button className="ghost" type="button" onClick={() => void onReport()}>
                Rapport
              </button>
              <button className="ghost" type="button" onClick={() => void onDownloadReport()}>
                Télécharger
              </button>
              <button className="ghost" type="button" onClick={() => void onOpenCase()}>
                {detail.case ? `Dossier #${detail.case.case_id}` : "Ouvrir un dossier"}
              </button>
            </div>
            <form onSubmit={onSave}>
              <label>
                Identifiant analyste
                <input value={analyst} readOnly />
              </label>
              <label>
                Décision
                <select value={decision} onChange={(event) => setDecision(event.target.value)}>
                  <option value="needs_investigation">À investiguer</option>
                  <option value="accepted">Signal retenu</option>
                  <option value="rejected">Signal écarté</option>
                </select>
              </label>
              <label>
                Commentaire
                <textarea value={comment} onChange={(event) => setComment(event.target.value)} />
              </label>
              <button className="primary" type="submit">
                Enregistrer
              </button>
            </form>
            {report ? (
              <section className="report-box">
                <h3>Rapport</h3>
                <p>{report.disclaimer}</p>
                <p className="muted">Généré le {report.generated_at}</p>
                <p>
                  {report.graph
                    ? `${report.graph.nodes.length} comptes voisins, ${report.graph.cycles.length} cycle(s) court(s).`
                    : report.graph_error}
                </p>
                <p className="muted">{report.decisions.length} décision(s) déjà enregistrée(s).</p>
              </section>
            ) : null}
            {notice ? <p className="notice">{notice}</p> : null}
            <ol>
              {detail.decisions.map((item) => (
                <li key={item.decision_id}>
                  {item.decided_at} · {item.analyst_id} · {DECISION_LABEL[item.decision] ?? item.decision}
                </li>
              ))}
            </ol>
          </div>
        </div>
      ) : null}
    </div>
  );
}
