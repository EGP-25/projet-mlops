export type Reason = {
  feature?: string;
  text?: string;
  value?: string | number;
  shap?: number;
};

export type Alert = {
  alert_id: number;
  tx_id: number;
  account_id: string;
  scoring_date: string;
  risk_score: number;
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
  max_score: number;
  n_alerts: number;
  last_date: string;
  last_status: string | null;
};

export type ModelInfo = {
  ready: boolean;
  model_version: string | null;
  threshold: number | null;
  git_commit: string | null;
  data_hash: string | null;
  metrics: Record<string, number | string>;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const retryable = !init?.method || init.method === "GET";
  let lastError: unknown;
  for (let attempt = 0; attempt < (retryable ? 3 : 1); attempt += 1) {
    try {
      const response = await fetch(`/api${path}`, init);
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

export function getOverview(): Promise<Overview> {
  return request("/v1/console/overview");
}

export function getAlerts(params: URLSearchParams): Promise<{ total: number; items: Alert[] }> {
  return request(`/v1/console/alerts?${params.toString()}`);
}

export function getAlert(alertId: number): Promise<Alert & { history: Alert[]; decisions: Decision[] }> {
  return request(`/v1/console/alerts/${alertId}`);
}

export function saveDecision(
  alertId: number,
  body: { analyst_id: string; decision: string; comment: string },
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

export function getAccount(accountId: string): Promise<{ account_id: string; items: Alert[] }> {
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
