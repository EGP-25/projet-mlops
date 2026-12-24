export type Reason = {
  feature?: string;
  text?: string;
  value?: string | number;
  shap?: number;
};

export type RankingMethod = "official" | "raw_score";

export type Alert = {
  alert_id: number;
  tx_id: number;
  account_id?: string;
  account_masked?: string;
  scoring_date: string;
  risk_score: number;
  raw_score?: number | null;
  ranking_score?: number;
  ranking_method?: RankingMethod;
  ranking_label?: string;
  reasons: Reason[];
  model_version: string;
  threshold: number;
  status: string;
  last_decision?: string | null;
  last_analyst?: string | null;
};

export type Decision = {
  decision_id: number;
  analyst_id: string;
  decision: string;
  comment: string | null;
  decided_at: string;
};

export type Overview = {
  n_alerts: number;
  counts: { open: number; in_investigation: number; closed: number };
  days: string[];
  daily_runs: Array<{
    scoring_date: string;
    n_scored: number;
    n_above_threshold: number;
    n_alerts: number;
    n_overflow: number;
  }>;
  latest_drift: DriftReport | null;
  metrics: Record<string, number | string>;
  ranking_method?: RankingMethod;
  ranking_label?: string;
};

export type DriftReport = {
  report_id: number;
  report_date: string;
  drift_share: number;
  status: string;
  html_path: string | null;
};

export type AccountSummary = {
  account_id: string;
  account_masked?: string;
  max_score: number;
  n_alerts: number;
  last_date: string;
  last_status: string | null;
};

export type SessionUser = {
  username: string;
  role: "analyst" | "supervisor" | "admin" | "service";
  auth?: string;
};

export type AdminUser = {
  username: string;
  role: string;
  active: number;
  created_at: string;
};

export type AuditEvent = {
  event_id: number;
  actor: string;
  role: string;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  result: string;
  created_at: string;
};

export type GraphNode = {
  account_id: string;
  role: "src" | "dst" | "peer";
  in_cycle: boolean;
};

export type GraphTransfer = {
  tx_id: number;
  ts: string;
  amount_paid: number;
  src_account?: string;
  dst_account?: string;
};

export type GraphEdge = {
  src_account: string;
  dst_account: string;
  n_transfers: number;
  amount_paid: number;
  tx_ids: number[];
  alert_edge: boolean;
  transfers?: GraphTransfer[];
  first_ts?: string;
  last_ts?: string;
  self_transfer?: boolean;
};

export type TemporalBound = {
  start: string;
  end: string;
  end_inclusive: boolean;
  future_excluded: boolean;
};

export type AlertGraph = {
  tx_id: number;
  src_account: string;
  dst_account: string;
  amount_paid: number;
  ts: string;
  lookback: string;
  window_start?: string;
  window_end?: string;
  hop_limit?: number;
  nodes: GraphNode[];
  edges: GraphEdge[];
  cycles: string[][];
  truncated: boolean;
  temporal_bound?: TemporalBound;
};

export type NetworkLookback = "6h" | "24h" | "72h";

export type NetworkCycle = {
  accounts: string[];
  transactions: GraphTransfer[];
  started_at: string;
  ended_at: string;
  duration_seconds: number;
  amount_initial: number;
  amount_returned: number;
};

export type NetworkCommunity = {
  community_id: number;
  size: number;
  accounts: string[];
  n_transactions_internal_edges: number;
  volume: number;
  central_accounts: string[];
};

export type NetworkFlow = {
  account_id: string;
  in_amount: number;
  out_amount: number;
  in_minus_out: number;
  n_in: number;
  n_out: number;
  n_sources: number;
  n_destinations: number;
  top_source_share: number | null;
  top_destination_share: number | null;
  median_redistribution_seconds: number | null;
};

export type NetworkPattern = {
  pattern: string;
  accounts: string[];
  transactions: GraphTransfer[];
};

export type NetworkCriterion = {
  criterion: string;
  label: string;
  max_points: number;
  points: number;
  evidence: unknown[];
};

export type AlertNetwork = {
  alert_id: number;
  tx_id: number;
  cached: boolean;
  lookback: NetworkLookback;
  temporal_bound: TemporalBound;
  graph: AlertGraph;
  cycles: NetworkCycle[];
  communities: NetworkCommunity[];
  centrality: {
    degree: Record<string, number>;
    betweenness: Record<string, number>;
    pagerank: Record<string, number>;
  };
  flows: NetworkFlow[];
  patterns: NetworkPattern[];
  network_score_experimental: {
    name: string;
    value: number;
    max_value: number;
    method: string;
    criteria: NetworkCriterion[];
    modifies_official_ranking: boolean;
  };
  disclaimer: string;
  compute_ms: number;
  n_local_transactions: number;
};

export type CaseEvent = {
  event_id: number;
  analyst_id: string;
  action: string;
  detail: string | null;
  created_at: string;
};

export type CaseFile = {
  case_id: number;
  title: string;
  priority: string;
  status: string;
  analyst_id: string | null;
  created_at: string;
  updated_at: string;
  alert_ids: number[];
  events: CaseEvent[];
};

export type ShapContribution = {
  feature: string;
  value: string | number | boolean | null;
  shap: number;
  direction: "positive" | "negative" | "neutral";
  text?: string | null;
};

export type AlertExplanation = {
  alert_id: number;
  tx_id: number;
  cached: boolean;
  scores: {
    risk_score: number;
    raw_score: number | null;
    recomputed_risk_score?: number | null;
    recomputed_raw_score?: number | null;
    threshold: number | null;
    note: string;
  };
  facts: {
    alert_id: number;
    tx_id: number;
    scoring_date?: string;
    timestamp?: string | null;
    amount_paid?: number | null;
    payment_format?: string | null;
    currency_paid?: string | null;
    account_id?: string | null;
    account_masked?: string | null;
    src_account?: string | null;
    src_account_masked?: string | null;
    dst_account?: string | null;
    dst_account_masked?: string | null;
  };
  model: {
    available: boolean;
    method: string | null;
    reason: string | null;
    fallback_message: string | null;
    fallback_reasons: Reason[];
    feature_order: string[];
    base_value: number | null;
    sum_contributions: number | null;
    reconstructed_raw_score: number | null;
    model_raw_score?: number | null;
    model_risk_score?: number | null;
    contributions: ShapContribution[];
    n_positive: number;
    n_negative: number;
    disclaimer: string;
    shap_ms: number | null;
  };
  history: {
    available: boolean;
    reason?: string | null;
    cutoff?: string | null;
    strictly_before: boolean;
    account_id?: string;
    account_masked?: string;
    n_prior_transfers?: number;
    outgoing?: { n: number; total: number; mean: number | null; last_amount: number | null; last_ts: string | null };
    incoming?: { n: number; total: number; mean: number | null; last_amount: number | null; last_ts: string | null };
    frequency_per_day?: number | null;
    span_days?: number | null;
    evolution?: { older_mean: number; recent_mean: number; delta: number } | null;
    unusual_vs_history?: { current_amount: number; historical_mean_out: number; ratio_to_mean: number } | null;
  };
  fallback_reasons: Reason[];
  disclaimer: string;
};

export type InvestigationReport = {
  generated_at: string;
  disclaimer: string;
  alert: {
    alert_id: number;
    tx_id: number;
    account_id: string;
    scoring_date: string;
    risk_score: number;
    raw_score?: number | null;
    ranking_score?: number;
    ranking_method?: RankingMethod;
    ranking_label?: string;
    threshold: number;
    status: string;
    model_version: string;
    reasons: Reason[];
  };
  decisions: Decision[];
  graph: AlertGraph | null;
  graph_error: string | null;
};

export type ModelInfo = {
  ready: boolean;
  model_version: string | null;
  threshold: number | null;
  model_type?: string | null;
  git_commit: string | null;
  data_hash: string | null;
  metrics: Record<string, number | string>;
  ranking_method?: RankingMethod;
  ranking_label?: string;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const retryable = !init?.method || init.method === "GET";
  let lastError: unknown;
  for (let attempt = 0; attempt < (retryable ? 3 : 1); attempt += 1) {
    try {
      const response = await fetch(`/api${path}`, { credentials: "include", ...init });
      if (!response.ok) {
        let detail = "La console n'a pas pu joindre le service.";
        try {
          const payload = (await response.json()) as { detail?: string };
          if (payload.detail) {
            detail = payload.detail;
          }
        } catch {
          detail = "La console n'a pas pu joindre le service.";
        }
        throw new Error(detail);
      }
      return (await response.json()) as T;
    } catch (error) {
      lastError = error;
      const network = error instanceof TypeError;
      if (!retryable || !network || attempt === 2) {
        break;
      }
      await new Promise((resolve) => window.setTimeout(resolve, 250 * (attempt + 1)));
    }
  }
  throw lastError instanceof Error ? lastError : new Error("La console n'a pas pu joindre le service.");
}

export function getHealth(): Promise<{ status: string; model_version?: string }> {
  return request("/health");
}

export function login(username: string, password: string): Promise<SessionUser> {
  return request("/v1/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
}

export function logout(): Promise<{ status: string }> {
  return request("/v1/auth/logout", { method: "POST" });
}

export function getMe(): Promise<SessionUser> {
  return request("/v1/auth/me");
}

export function getAdminUsers(): Promise<{ items: AdminUser[] }> {
  return request("/v1/admin/users");
}

export function createAdminUser(body: { username: string; password: string; role: string }): Promise<AdminUser> {
  return request("/v1/admin/users", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function getAuditLog(): Promise<{ items: AuditEvent[] }> {
  return request("/v1/admin/audit?limit=50");
}

export function getSecuritySettings(): Promise<{ session_hours: string }> {
  return request("/v1/admin/settings");
}

export function setSessionHours(value: string): Promise<{ session_hours: string }> {
  return request("/v1/admin/settings/session_hours", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ value }),
  });
}

export function getOverview(): Promise<Overview> {
  return request("/v1/console/overview");
}

export function getAlerts(
  params: URLSearchParams,
): Promise<{ total: number; items: Alert[]; ranking_method?: RankingMethod; ranking_label?: string }> {
  return request(`/v1/console/alerts?${params.toString()}`);
}

export function getAlert(alertId: number): Promise<Alert & { history: Alert[]; decisions: Decision[]; case: CaseFile | null }> {
  return request(`/v1/console/alerts/${alertId}`);
}

export function saveDecision(
  alertId: number,
  body: { analyst_id?: string; decision: string; comment: string },
): Promise<{ alert: Alert; decisions: Decision[] }> {
  return request(`/v1/console/alerts/${alertId}/decisions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function getAccounts(): Promise<{ items: AccountSummary[] }> {
  return request("/v1/console/accounts");
}

export function getAccount(accountId: string): Promise<{ account_id: string; account_masked?: string; items: Alert[] }> {
  return request(`/v1/console/accounts/${encodeURIComponent(accountId)}`);
}

export function getDrift(): Promise<{ items: DriftReport[] }> {
  return request("/v1/console/drift");
}

export function getModel(): Promise<ModelInfo> {
  return request("/v1/console/model");
}

export function rescore(alertId: number): Promise<Record<string, unknown>> {
  return request(`/v1/console/alerts/${alertId}/rescore`, { method: "POST" });
}

export function getAlertGraph(alertId: number, lookback?: NetworkLookback): Promise<AlertGraph> {
  const query = lookback ? `?lookback=${lookback}` : "";
  return request(`/v1/console/alerts/${alertId}/graph${query}`);
}

export function getAlertNetwork(alertId: number, lookback: NetworkLookback = "72h"): Promise<AlertNetwork> {
  return request(`/v1/console/alerts/${alertId}/network?lookback=${lookback}`);
}

export function getAlertExplanation(alertId: number): Promise<AlertExplanation> {
  return request(`/v1/console/alerts/${alertId}/explanation`);
}

export function getAlertReport(alertId: number): Promise<InvestigationReport> {
  return request(`/v1/console/alerts/${alertId}/report`);
}

export async function getAlertReportHtml(alertId: number): Promise<string> {
  const response = await fetch(`/api/v1/console/alerts/${alertId}/report.html`, { credentials: "include" });
  if (!response.ok) {
    throw new Error("Le rapport HTML n'a pas pu être généré.");
  }
  return response.text();
}

export function getCases(): Promise<{ items: CaseFile[] }> {
  return request("/v1/console/cases");
}

export function createCase(body: { analyst_id?: string; alert_id: number }): Promise<CaseFile> {
  return request("/v1/console/cases", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function addCaseEvent(
  caseId: number,
  body: { analyst_id?: string; action: string; detail: string },
): Promise<CaseFile> {
  return request(`/v1/console/cases/${caseId}/events`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}
