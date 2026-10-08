import type {
  EconomicBrainStatus,
  ReferenceStatus,
  SearchBudget,
  ActivityResponse,
  CompanyResponse,
  EquityPoint,
  JobLogResponse,
  JobRun,
  JsonRecord,
  LabFindings,
  LabTrialsResponse,
  MonitorResponse,
  Phase4Diagnostics,
  Phase4Response,
  QuantRunResponse,
  QuantRunsResponse,
  ResearchWorkQueueResponse,
  ResourceResponse,
  WorldResponse,
} from "./types";
import type { LibraryResponse, LibraryVersion, AcademicMethod } from "./academicTypes";

import type { ProjectFocus } from "./projectFocus";
import type { FixedIncomeStatus } from "./fixedIncomeTypes";
import type {
  TesBondParams, TesBondResponse, TesCatalogResponse, TesEnvelope, TesForecastsResponse,
  TesSeriesResponse, TesSnapshot, TesSummary,
} from "./tesTypes";

const configuredBase = import.meta.env.VITE_ATLAS_API_URL as string | undefined;
// A production build is served by the Atlas API itself, so it talks to its own origin.
const defaultBase = import.meta.env.DEV ? "http://127.0.0.1:8765/api" : "/api";
export const API_BASE = (configuredBase || defaultBase).replace(/\/$/, "");

export class AtlasApiError extends Error {
  constructor(
    message: string,
    readonly status?: number,
  ) {
    super(message);
    this.name = "AtlasApiError";
  }
}

async function request<T>(path: string, init: RequestInit, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...init, cache: "no-store", signal });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new AtlasApiError("Sin conexión con el servidor local de Atlas.");
  }
  if (!response.ok) {
    let detail = `Atlas respondió ${response.status}.`;
    try {
      const body = (await response.json()) as { error?: { message?: string } };
      if (body.error?.message) detail = body.error.message;
    } catch {
      // keep the status text
    }
    throw new AtlasApiError(detail, response.status);
  }
  return (await response.json()) as T;
}

const getJson = <T,>(path: string, signal?: AbortSignal) =>
  request<T>(path, { method: "GET", headers: { Accept: "application/json" } }, signal);

export const atlasApi = {
  projectFocus: (signal?: AbortSignal) => getJson<ProjectFocus>("/project-focus", signal),
  fixedIncome: (signal?: AbortSignal) => getJson<FixedIncomeStatus>("/fixed-income/status", signal),
  tesSummary: (signal?: AbortSignal) => getJson<TesSummary>("/tes/summary", signal),
  tesAnalytics: (signal?: AbortSignal) => getJson<TesSnapshot>("/tes/analytics/latest", signal),
  tesSeries: (ids: string[], signal?: AbortSignal) =>
    getJson<TesSeriesResponse>(`/tes/series?ids=${ids.map(encodeURIComponent).join(",")}`, signal),
  tesBond: (params: TesBondParams, signal?: AbortSignal) => {
    const query = new URLSearchParams({
      coupon: String(params.coupon), maturity_years: String(params.maturity_years), frequency: String(params.frequency),
    });
    if (params.yield !== undefined) query.set("yield", String(params.yield));
    else if (params.price !== undefined) query.set("price", String(params.price));
    return getJson<TesBondResponse>(`/tes/bond?${query.toString()}`, signal);
  },
  tesCatalog: (signal?: AbortSignal) => getJson<TesCatalogResponse>("/tes/catalog", signal),
  tesCatalogInstance: (product: string, instance: string, signal?: AbortSignal) =>
    getJson<TesEnvelope>(`/tes/catalog/${encodeURIComponent(product)}/${encodeURIComponent(instance)}`, signal),
  tesForecasts: (signal?: AbortSignal) => getJson<TesForecastsResponse>("/tes/forecasts", signal),
  tesMonitorPageUrl: () => `${API_BASE}/tes/monitor/latest/page.html`,
  tesMonitorCardSvgUrl: () => `${API_BASE}/tes/monitor/latest/card.svg`,
  tesMonitorCardPngUrl: () => `${API_BASE}/tes/monitor/latest/card.png`,
  library: (signal?: AbortSignal) => getJson<LibraryResponse>("/library", signal),
  academicMethods: (module: string, signal?: AbortSignal) =>
    getJson<{methods: AcademicMethod[]}>(`/library/methods?module=${encodeURIComponent(module)}`, signal),
  pdfUrl: (paperId: string, hash: string) => `${API_BASE}/library/papers/${encodeURIComponent(paperId)}/pdf/${encodeURIComponent(hash)}`,
  importPdf: (paperId: string, file: File, source: string, rights: string) =>
    request<{version: LibraryVersion}>(`/library/papers/${encodeURIComponent(paperId)}/pdf`, {
      method: "POST", body: file,
      headers: { "Content-Type": "application/pdf", "X-Atlas-Action": "import",
        "X-Atlas-Source": encodeURIComponent(source), "X-Atlas-Rights": encodeURIComponent(rights) },
    }),
  reference: (signal?: AbortSignal) => getJson<ReferenceStatus>("/quant/reference", signal),
  economicBrain: (signal?: AbortSignal) => getJson<EconomicBrainStatus>("/economic-brain/status", signal),
  searchBudget: (runId: string, signal?: AbortSignal) => getJson<SearchBudget>(`/quant/runs/${encodeURIComponent(runId)}/search-budget`, signal),
  monitor: (signal?: AbortSignal) => getJson<MonitorResponse>("/monitor", signal),
  activity: (signal?: AbortSignal) => getJson<ActivityResponse>("/activity", signal),
  jobLog: (runId: string, signal?: AbortSignal) =>
    getJson<JobLogResponse>(`/jobs/${encodeURIComponent(runId)}/log`, signal),
  runJob: (jobId: string) =>
    request<{ run: JobRun }>(`/jobs/${encodeURIComponent(jobId)}/run`, {
      method: "POST",
      headers: { Accept: "application/json", "X-Atlas-Action": "run" },
    }),
  labFindings: (signal?: AbortSignal) => getJson<LabFindings>("/lab/findings", signal),
  labTrials: (signal?: AbortSignal) => getJson<LabTrialsResponse>("/lab/trials?limit=60", signal),
  company: (ticker: string, signal?: AbortSignal) =>
    getJson<CompanyResponse>(`/companies/${encodeURIComponent(ticker)}`, signal),
  companyResource: <T = JsonRecord[]>(ticker: string, resource: string, signal?: AbortSignal) =>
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
  latestPhase4: (signal?: AbortSignal) => getJson<Phase4Response>("/phase4/latest", signal),
  phase4Status: (signal?: AbortSignal) => getJson<Phase4Diagnostics>("/phase4/status", signal),
  latestWork: (signal?: AbortSignal) => getJson<ResearchWorkQueueResponse>("/work/latest", signal),
  latestWorld: (signal?: AbortSignal) => getJson<WorldResponse>("/world/latest", signal),
};
