import type {
  AuditResponse,
  AutomationResponse,
  CompanyResponse,
  DecisionJournalResponse,
  EquityPoint,
  JsonRecord,
  QuantRunResponse,
  QuantRunsResponse,
  ResourceResponse,
  ResearchOpsResponse,
  ResearchOpsRunsResponse,
  ResearchWorkQueueResponse,
  StatusResponse,
  WatchlistResponse,
} from "./types";

const configuredBase = import.meta.env.VITE_ATLAS_API_URL as string | undefined;
export const API_BASE = (configuredBase || "http://127.0.0.1:8765/api").replace(/\/$/, "");

export class AtlasApiError extends Error {
  constructor(
    message: string,
    readonly status?: number,
  ) {
    super(message);
    this.name = "AtlasApiError";
  }
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method: "GET",
      headers: { Accept: "application/json" },
      cache: "no-store",
      signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new AtlasApiError("La API local de Atlas no está disponible.");
  }

  if (!response.ok) {
    throw new AtlasApiError(`Atlas respondió ${response.status}.`, response.status);
  }
  return (await response.json()) as T;
}

export const atlasApi = {
  status: (signal?: AbortSignal) => getJson<StatusResponse>("/status", signal),
  watchlist: (signal?: AbortSignal) => getJson<WatchlistResponse>("/watchlist", signal),
  company: (ticker: string, signal?: AbortSignal) =>
    getJson<CompanyResponse>(`/companies/${encodeURIComponent(ticker)}`, signal),
  companyResource: <T = JsonRecord[]>(
    ticker: string,
    resource: string,
    signal?: AbortSignal,
  ) =>
    getJson<ResourceResponse<T>>(
      `/companies/${encodeURIComponent(ticker)}/${encodeURIComponent(resource)}?limit=10000`,
      signal,
    ),
  quantRuns: (signal?: AbortSignal) => getJson<QuantRunsResponse>("/quant/runs", signal),
  quantRun: (runId: string, signal?: AbortSignal) =>
    getJson<QuantRunResponse>(`/quant/runs/${encodeURIComponent(runId)}`, signal),
  quantTable: <T = EquityPoint[]>(runId: string, table: string, signal?: AbortSignal) =>
    getJson<ResourceResponse<T>>(
      `/quant/runs/${encodeURIComponent(runId)}/${encodeURIComponent(table)}?limit=10000`,
      signal,
    ),
  latestAudit: (signal?: AbortSignal) => getJson<AuditResponse>("/audits/latest", signal),
  automationRuns: (signal?: AbortSignal) =>
    getJson<AutomationResponse>("/automation/runs", signal),
  latestOperations: (signal?: AbortSignal) =>
    getJson<ResearchOpsResponse>("/operations/latest", signal),
  operationsRuns: (signal?: AbortSignal) =>
    getJson<ResearchOpsRunsResponse>("/operations/runs?limit=50", signal),
  latestDecisions: (signal?: AbortSignal) =>
    getJson<DecisionJournalResponse>("/decisions/latest", signal),
  latestWork: (signal?: AbortSignal) =>
    getJson<ResearchWorkQueueResponse>("/work/latest", signal),
};
