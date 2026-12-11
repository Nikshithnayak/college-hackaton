import type {
  AnalysisReport,
  CompareResult,
  CorpusStats,
  CyberDoctorResponse,
  CyberHuntReport,
  CyberHuntSummary,
  DisambiguateResponse,
  ForwardHopResult,
  HealthStatus,
  InvestigationReport,
  InvestigationSummary,
  JobStatusResponse,
  LedgerVerifyResult,
  RadarItem,
  ReportSummary,
  ScraperDoctorReport,
  ThreatAlertItem,
  WatchlistItem
} from "./types";

export function getApiBase(): string {
  if (process.env.NEXT_PUBLIC_API_BASE) {
    return process.env.NEXT_PUBLIC_API_BASE;
  }
  if (typeof window !== "undefined" && window.location?.hostname) {
    return `${window.location.protocol}//${window.location.hostname}:8000`;
  }
  return "http://127.0.0.1:8000";
}

async function parseJsonOrThrow<T>(resp: Response): Promise<T> {
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || `Request failed (${resp.status})`);
  }
  return data as T;
}

export async function fetchHealth(): Promise<HealthStatus> {
  const resp = await fetch(`${getApiBase()}/api/health`, { cache: "no-store" });
  return parseJsonOrThrow<HealthStatus>(resp);
}

export async function submitMediaAnalysis(params: {
  file?: File | null;
  caption?: string;
  analysis_mode?: "auto" | "deepfake" | "misinformation";
}): Promise<{ job_id: string }> {
  const form = new FormData();
  if (params.file) {
    form.append("file", params.file);
  }
  if (params.caption && params.caption.trim()) {
    form.append("caption", params.caption.trim());
  }
  form.append("source_type", "upload");
  form.append("analysis_mode", params.analysis_mode || "auto");

  const resp = await fetch(`${getApiBase()}/api/analyze`, {
    method: "POST",
    body: form
  });
  return parseJsonOrThrow<{ job_id: string }>(resp);
}

export async function submitUrlAnalysis(params: {
  url: string;
  caption?: string;
  analysis_mode?: "auto" | "deepfake" | "misinformation";
}): Promise<{ job_id: string }> {
  const resp = await fetch(`${getApiBase()}/api/analyze/url`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      url: params.url.trim(),
      caption: params.caption?.trim() || null,
      source_type: "url",
      analysis_mode: params.analysis_mode || "auto"
    })
  });
  return parseJsonOrThrow<{ job_id: string }>(resp);
}

export async function fetchJobStatus(jobId: string): Promise<JobStatusResponse> {
  const resp = await fetch(`${getApiBase()}/api/jobs/${jobId}`, { cache: "no-store" });
  return parseJsonOrThrow<JobStatusResponse>(resp);
}

export function subscribeJobEvents(
  jobId: string,
  onUpdate: (job: JobStatusResponse) => void,
  onError: (message: string) => void
): () => void {
  let closed = false;
  const base = getApiBase();
  const es = new EventSource(`${base}/api/jobs/${jobId}/events`);

  es.addEventListener("progress", (ev: MessageEvent) => {
    if (closed) return;
    try {
      const parsed = JSON.parse(ev.data) as JobStatusResponse;
      onUpdate(parsed);
      if (parsed.status === "completed" || parsed.status === "failed") {
        closed = true;
        es.close();
      }
    } catch {
      // ignore malformed frame
    }
  });

  es.onerror = async () => {
    if (closed) return;
    es.close();
    try {
      const latest = await fetchJobStatus(jobId);
      onUpdate(latest);
      if (latest.status !== "completed" && latest.status !== "failed") {
        const timer = setInterval(async () => {
          if (closed) {
            clearInterval(timer);
            return;
          }
          try {
            const pol = await fetchJobStatus(jobId);
            onUpdate(pol);
            if (pol.status === "completed" || pol.status === "failed") {
              closed = true;
              clearInterval(timer);
            }
          } catch (err) {
            closed = true;
            clearInterval(timer);
            onError(err instanceof Error ? err.message : "Lost connection to analysis job.");
          }
        }, 1000);
      }
    } catch (err) {
      onError(err instanceof Error ? err.message : "Unable to track analysis job.");
    }
  };

  return () => {
    closed = true;
    es.close();
  };
}

export async function fetchRecentReports(
  limit = 12,
  query?: string,
  verdict?: string,
  modality?: string
): Promise<ReportSummary[]> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (query && query.trim()) params.set("q", query.trim());
  if (verdict && verdict !== "All") params.set("verdict", verdict);
  if (modality && modality !== "All") params.set("modality", modality);
  const resp = await fetch(`${getApiBase()}/api/reports?${params.toString()}`, { cache: "no-store" });
  return parseJsonOrThrow<ReportSummary[]>(resp);
}

export async function fetchCorpusStats(): Promise<CorpusStats> {
  const resp = await fetch(`${getApiBase()}/api/stats`, { cache: "no-store" });
  return parseJsonOrThrow<CorpusStats>(resp);
}

export async function verifyLedgerIntegrity(): Promise<LedgerVerifyResult> {
  const resp = await fetch(`${getApiBase()}/api/ledger/verify`, { cache: "no-store" });
  return parseJsonOrThrow<LedgerVerifyResult>(resp);
}

export async function fetchScraperDoctor(live = false): Promise<ScraperDoctorReport> {
  const qs = live ? "?live=true" : "";
  const resp = await fetch(`${getApiBase()}/api/scraper/doctor${qs}`, { cache: "no-store" });
  return parseJsonOrThrow<ScraperDoctorReport>(resp);
}

export async function disambiguateTarget(
  q: string,
  context?: string
): Promise<DisambiguateResponse> {
  const params = new URLSearchParams({ q: q.trim() });
  if (context && context.trim()) params.set("context", context.trim());
  const resp = await fetch(`${getApiBase()}/api/investigate/disambiguate?${params.toString()}`, {
    cache: "no-store"
  });
  return parseJsonOrThrow<DisambiguateResponse>(resp);
}

export async function startTargetInvestigation(payload: {
  query_name: string;
  context_hint?: string | null;
  selected_qid?: string | null;
  sweep_depth?: "fast" | "deep";
}): Promise<{ job_id: string }> {
  const resp = await fetch(`${getApiBase()}/api/investigate/start`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  return parseJsonOrThrow<{ job_id: string }>(resp);
}

export async function fetchInvestigations(limit = 15): Promise<InvestigationSummary[]> {
  const resp = await fetch(`${getApiBase()}/api/investigations?limit=${limit}`, {
    cache: "no-store"
  });
  return parseJsonOrThrow<InvestigationSummary[]>(resp);
}

export async function fetchInvestigationDetail(invId: string): Promise<InvestigationReport> {
  const resp = await fetch(`${getApiBase()}/api/investigations/${invId}`, {
    cache: "no-store"
  });
  return parseJsonOrThrow<InvestigationReport>(resp);
}

export async function compareMediaFiles(params: {
  fileA?: File | null;
  caseIdA?: string | null;
  fileB: File;
}): Promise<CompareResult> {
  const form = new FormData();
  if (params.fileA) form.append("file_a", params.fileA);
  if (params.caseIdA && params.caseIdA.trim()) form.append("case_id_a", params.caseIdA.trim());
  form.append("file_b", params.fileB);
  const resp = await fetch(`${getApiBase()}/api/compare`, {
    method: "POST",
    body: form
  });
  return parseJsonOrThrow<CompareResult>(resp);
}

export async function fetchReport(id: string): Promise<AnalysisReport> {
  const resp = await fetch(`${getApiBase()}/api/reports/${id}`, { cache: "no-store" });
  return parseJsonOrThrow<AnalysisReport>(resp);
}

export async function fetchRadarFeed(category = "All"): Promise<RadarItem[]> {
  const qs = category && category !== "All" ? `?category=${encodeURIComponent(category)}` : "";
  const resp = await fetch(`${getApiBase()}/api/radar${qs}`, { cache: "no-store" });
  return parseJsonOrThrow<RadarItem[]>(resp);
}

export async function refreshRadarFeed(): Promise<{ sync: { fetched_total: number; newly_added: number }; items: RadarItem[] }> {
  const resp = await fetch(`${getApiBase()}/api/radar/refresh`, { method: "POST" });
  return parseJsonOrThrow(resp);
}

export async function auditRadarItem(
  itemId: string
): Promise<{ already_audited: boolean; report_id: string; job_id: string | null }> {
  const resp = await fetch(`${getApiBase()}/api/radar/${itemId}/audit`, { method: "POST" });
  return parseJsonOrThrow(resp);
}

export async function runForwardStressTest(reportId: string): Promise<ForwardHopResult[]> {
  const resp = await fetch(`${getApiBase()}/api/reports/${reportId}/stress-test`, {
    method: "POST"
  });
  return parseJsonOrThrow<ForwardHopResult[]>(resp);
}

export async function runCyberHunt(params: {
  target_input: string;
  include_typosquats?: boolean;
  run_agent_debate?: boolean;
  file?: File | null;
}): Promise<CyberHuntReport> {
  const form = new FormData();
  form.append("target_input", params.target_input || "");
  form.append("include_typosquats", String(params.include_typosquats ?? true));
  form.append("run_agent_debate", String(params.run_agent_debate ?? true));
  if (params.file) form.append("file", params.file);
  const resp = await fetch(`${getApiBase()}/api/hunt/run`, {
    method: "POST",
    body: form
  });
  return parseJsonOrThrow<CyberHuntReport>(resp);
}

export async function fetchCyberHunts(limit = 15): Promise<CyberHuntSummary[]> {
  const resp = await fetch(`${getApiBase()}/api/hunts?limit=${limit}`, { cache: "no-store" });
  return parseJsonOrThrow<CyberHuntSummary[]>(resp);
}

export async function fetchCyberHuntDetail(huntId: string): Promise<CyberHuntReport> {
  const resp = await fetch(`${getApiBase()}/api/hunts/${huntId}`, { cache: "no-store" });
  return parseJsonOrThrow<CyberHuntReport>(resp);
}

export function getCyberHuntStixUrl(huntId: string): string {
  return `${getApiBase()}/api/hunts/${huntId}/stix.json`;
}

export async function fetchCyberDoctor(): Promise<CyberDoctorResponse> {
  const resp = await fetch(`${getApiBase()}/api/cyber/doctor`, { cache: "no-store" });
  return parseJsonOrThrow<CyberDoctorResponse>(resp);
}

export async function syncCyberFeeds(): Promise<{ sync: Record<string, unknown>; feed_counts: Record<string, number> }> {
  const resp = await fetch(`${getApiBase()}/api/cyber/sync`, { method: "POST" });
  return parseJsonOrThrow(resp);
}

export async function fetchWatchlists(): Promise<WatchlistItem[]> {
  const resp = await fetch(`${getApiBase()}/api/watchlists`, { cache: "no-store" });
  return parseJsonOrThrow<WatchlistItem[]>(resp);
}

export async function createWatchlist(payload: {
  watch_type: "target_qid" | "domain_brand";
  target_query: string;
  entity_qid?: string | null;
  interval_minutes?: number;
}): Promise<WatchlistItem> {
  const resp = await fetch(`${getApiBase()}/api/watchlists`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  return parseJsonOrThrow<WatchlistItem>(resp);
}

export async function triggerWatchlistRun(watchlistId: string): Promise<{ alerts_created: number }> {
  const resp = await fetch(`${getApiBase()}/api/watchlists/${watchlistId}/run`, { method: "POST" });
  return parseJsonOrThrow(resp);
}

export async function deleteWatchlist(watchlistId: string): Promise<void> {
  const resp = await fetch(`${getApiBase()}/api/watchlists/${watchlistId}`, { method: "DELETE" });
  await parseJsonOrThrow(resp);
}

export async function fetchThreatAlerts(unackOnly = false): Promise<ThreatAlertItem[]> {
  const resp = await fetch(`${getApiBase()}/api/alerts?unack_only=${unackOnly}`, { cache: "no-store" });
  return parseJsonOrThrow<ThreatAlertItem[]>(resp);
}

export async function ackThreatAlert(alertId: string): Promise<void> {
  const resp = await fetch(`${getApiBase()}/api/alerts/${alertId}/ack`, { method: "POST" });
  await parseJsonOrThrow(resp);
}

export async function updateReportReview(
  reportId: string,
  payload: { analyst_status: "needs_review" | "verified_by_analyst"; analyst_note?: string | null }
): Promise<AnalysisReport> {
  const resp = await fetch(`${getApiBase()}/api/reports/${reportId}/review`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  return parseJsonOrThrow<AnalysisReport>(resp);
}
