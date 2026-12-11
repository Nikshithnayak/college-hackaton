"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  AlertCircle,
  BellPlus,
  ExternalLink,
  Filter,
  Loader2,
  ShieldCheck
} from "lucide-react";
import { AnalysisProgressCard } from "@/components/AnalysisProgressCard";
import { RecentInvestigationsStrip } from "@/components/redesign/RecentInvestigationsStrip";
import { TabbedCasefileReport } from "@/components/redesign/TabbedCasefileReport";
import {
  UnifiedInvestigationInput,
  type InvestigationTrack
} from "@/components/redesign/UnifiedInvestigationInput";
import { StatusPill } from "@/components/ui/WorkbenchPrimitives";
import {
  createWatchlist,
  disambiguateTarget,
  fetchInvestigationDetail,
  fetchRecentReports,
  fetchReport,
  getCyberHuntStixUrl,
  runCyberHunt,
  startTargetInvestigation,
  submitMediaAnalysis,
  submitUrlAnalysis,
  subscribeJobEvents
} from "@/lib/api";
import type {
  AnalysisMode,
  AnalysisReport,
  CyberHuntReport,
  InvestigationReport,
  JobStatusResponse,
  ReportSummary
} from "@/lib/types";

function NewInvestigationWorkspace() {
  const searchParams = useSearchParams();
  const requestedReportId = searchParams.get("report");
  const requestedJobId = searchParams.get("job");
  const requestedTrack = searchParams.get("track");

  const [activeTrack, setActiveTrack] = useState<InvestigationTrack>(
    requestedTrack === "misinformation" ? "misinformation" : "deepfake"
  );

  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [recentReports, setRecentReports] = useState<ReportSummary[]>([]);
  const [recentLoading, setRecentLoading] = useState(true);

  const [activeMediaJobId, setActiveMediaJobId] = useState<string | null>(requestedJobId);
  const [activeTargetJob, setActiveTargetJob] = useState<JobStatusResponse | null>(null);

  const [activeView, setActiveView] = useState<"case" | "entity" | "cyber">("case");
  const [activeReport, setActiveReport] = useState<AnalysisReport | null>(null);
  const [entityReport, setEntityReport] = useState<InvestigationReport | null>(null);
  const [cyberReport, setCyberReport] = useState<CyberHuntReport | null>(null);
  const [loadingCase, setLoadingCase] = useState(false);
  const [watchlistSavedMsg, setWatchlistSavedMsg] = useState<string | null>(null);

  const loadRecent = useCallback(async (selectId?: string) => {
    setRecentLoading(true);
    try {
      const list = await fetchRecentReports(8);
      setRecentReports(list);
      const targetId = selectId || list[0]?.id;
      if (targetId) {
        setLoadingCase(true);
        try {
          const full = await fetchReport(targetId);
          setActiveReport(full);
          setActiveView("case");
        } finally {
          setLoadingCase(false);
        }
      }
    } catch {
      setErrorMsg("The archive could not be loaded. Check the backend connection and retry.");
    } finally {
      setRecentLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRecent(requestedReportId || undefined);
  }, [loadRecent, requestedReportId]);

  const targetJobId = activeTargetJob?.job_id;
  const targetJobStatus = activeTargetJob?.status;

  useEffect(() => {
    if (!targetJobId) return;
    if (targetJobStatus === "completed" || targetJobStatus === "failed") return;
    const unsub = subscribeJobEvents(
      targetJobId,
      (latest) => {
        setActiveTargetJob(latest);
        if (latest.status === "completed" && latest.report_id) {
          fetchInvestigationDetail(latest.report_id)
            .then((inv) => {
              setEntityReport(inv);
              setActiveView("entity");
            })
            .catch(() => {});
        } else if (latest.status === "failed" && latest.error_message) {
          setErrorMsg(latest.error_message);
        }
      },
      (err) => setErrorMsg(err)
    );
    return () => unsub();
  }, [targetJobId, targetJobStatus]);

  async function handleSubmitMedia(file: File, caption?: string, mode: AnalysisMode = "auto") {
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const res = await submitMediaAnalysis({ file, caption, analysis_mode: mode });
      setActiveTargetJob(null);
      setActiveMediaJobId(res.job_id);
      setActiveView("case");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to start analysis.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSubmitUrl(url: string, caption?: string, mode: AnalysisMode = "auto") {
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const res = await submitUrlAnalysis({ url, caption, analysis_mode: mode });
      setActiveTargetJob(null);
      setActiveMediaJobId(res.job_id);
      setActiveView("case");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to inspect URL.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSubmitTextClaim(claim: string, mode: AnalysisMode = "misinformation") {
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const res = await submitMediaAnalysis({ caption: claim, analysis_mode: mode });
      setActiveTargetJob(null);
      setActiveMediaJobId(res.job_id);
      setActiveView("case");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to inspect claim.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleResolveEntity(query: string, context?: string) {
    setErrorMsg(null);
    const res = await disambiguateTarget(query, context);
    return res.candidates;
  }

  async function handleLaunchEntitySweep(query: string, qid?: string, depth: "fast" | "deep" = "fast") {
    setErrorMsg(null);
    setSubmitting(true);
    setWatchlistSavedMsg(null);
    try {
      const { job_id } = await startTargetInvestigation({
        query_name: query,
        selected_qid: qid,
        sweep_depth: depth
      });
      setActiveMediaJobId(null);
      setActiveTargetJob({
        job_id,
        status: "queued",
        current_step: "Disambiguating subject and harvesting public records",
        progress_pct: 5,
        updated_at: ""
      });
      setActiveView("entity");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to launch entity investigation.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRunCyberCheck(rawInput: string, file?: File | null) {
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const res = await runCyberHunt({
        target_input: rawInput,
        include_typosquats: true,
        run_agent_debate: true,
        file: file || null
      });
      setCyberReport(res);
      setActiveMediaJobId(null);
      setActiveTargetJob(null);
      setActiveView("cyber");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Security check failed.");
    } finally {
      setSubmitting(false);
    }
  }

  function handleSelectRecent(id: string) {
    setLoadingCase(true);
    fetchReport(id)
      .then((r) => {
        setActiveReport(r);
        setActiveView("case");
      })
      .finally(() => setLoadingCase(false));
  }

  return (
    <div className="space-y-6 min-w-0">
      <div id="investigation-hub">
        <UnifiedInvestigationInput
          activeTrack={activeTrack}
          onTrackChange={setActiveTrack}
          submitting={submitting}
          onSubmitMedia={handleSubmitMedia}
          onSubmitUrl={handleSubmitUrl}
          onSubmitTextClaim={handleSubmitTextClaim}
          onResolveEntity={handleResolveEntity}
          onLaunchEntitySweep={handleLaunchEntitySweep}
          onRunCyberCheck={handleRunCyberCheck}
        />
      </div>

      <RecentInvestigationsStrip
        reports={recentReports}
        activeReportId={activeReport?.id}
        onSelectReport={handleSelectRecent}
        loading={recentLoading}
      />

      {errorMsg && (
        <div
          role="alert"
          className="case-card border-[var(--red)] p-3.5 text-xs text-[var(--red)] flex items-center gap-2"
        >
          <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="break-words flex-1">{errorMsg}</span>
          <button
            type="button"
            onClick={() => {
              setErrorMsg(null);
              void loadRecent(requestedReportId || undefined);
            }}
            className="cursor-pointer shrink-0 rounded-md border border-[var(--red)] px-2.5 py-1 font-medium hover:bg-[var(--red-soft)]"
          >
            Retry
          </button>
        </div>
      )}

      {activeMediaJobId && (
        <AnalysisProgressCard
          jobId={activeMediaJobId}
          onClear={() => setActiveMediaJobId(null)}
          onCompleted={(reportId) => {
            setActiveMediaJobId(null);
            loadRecent(reportId);
          }}
        />
      )}

      {activeTargetJob && activeTargetJob.status !== "completed" && activeTargetJob.status !== "failed" && (
        <div role="status" className="case-card p-4 space-y-2.5">
          <div className="flex items-center justify-between text-xs gap-2">
            <span className="inline-flex items-center gap-2 font-medium text-[var(--fg)] min-w-0">
              <Loader2 className="h-4 w-4 animate-spin text-[var(--mut)] shrink-0" />
              <span className="truncate">{activeTargetJob.current_step}</span>
            </span>
            <span className="case-mono font-medium tabular-nums text-[var(--fg)] shrink-0">
              {activeTargetJob.progress_pct}%
            </span>
          </div>
          <div className="h-1 w-full rounded-full bg-[var(--bd)] overflow-hidden">
            <div
              className="h-full bg-[var(--ink)] transition-all duration-300"
              style={{ width: `${Math.max(8, activeTargetJob.progress_pct)}%` }}
            />
          </div>
        </div>
      )}

      <div id="full-case-dossier" className="min-w-0">
        {loadingCase ? (
          <div className="case-card p-4 flex items-center gap-2 text-xs text-[var(--mut)]">
            <Loader2 className="h-3.5 w-3.5 animate-spin shrink-0" />
            Loading dossier...
          </div>
        ) : activeView === "case" && activeReport ? (
          <div className="pt-2 border-t border-[var(--bd)] min-w-0">
            <TabbedCasefileReport
              report={activeReport}
              onReportUpdated={setActiveReport}
              onAddClaimContext={() => {
                setActiveTrack("misinformation");
                document.getElementById("investigation-hub")?.scrollIntoView({ behavior: "smooth" });
              }}
              onUploadOriginalClick={() => {
                window.location.href = `/compare?case=${activeReport.id}`;
              }}
            />
          </div>
        ) : activeView === "entity" && entityReport ? (
          <div className="space-y-4 pt-2 border-t border-[var(--bd)] min-w-0">
            <div className="case-card p-5 space-y-3 min-w-0">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="flex items-start gap-3 min-w-0">
                  {entityReport.locked_entity.thumbnail_url && (
                    <img
                      src={entityReport.locked_entity.thumbnail_url}
                      alt={entityReport.locked_entity.label}
                      referrerPolicy="no-referrer"
                      className="h-12 w-12 rounded-md object-cover border border-[var(--bd)] shrink-0"
                    />
                  )}
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-base font-semibold m-0 text-[var(--fg)]">
                        {entityReport.locked_entity.label}
                      </h2>
                      <StatusPill tone="neutral" className="case-mono">
                        {entityReport.locked_entity.qid}
                      </StatusPill>
                      <StatusPill tone="ok">
                        <ShieldCheck className="h-3 w-3" />
                        {entityReport.counts.entity_verified_items} verified (
                        {entityReport.counts.rejected_homonyms} excluded)
                      </StatusPill>
                    </div>
                    <p className="text-xs text-[var(--mut)] m-0 mt-1">{entityReport.consensus_summary}</p>
                  </div>
                </div>

                <div className="flex flex-wrap gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={async () => {
                      await createWatchlist({
                        watch_type: "target_qid",
                        target_query: entityReport.locked_entity.label,
                        entity_qid: entityReport.locked_entity.qid,
                        interval_minutes: 60
                      });
                      setWatchlistSavedMsg("Added to watchlists.");
                    }}
                    className="cursor-pointer inline-flex items-center gap-1.5 rounded-md border border-[var(--bd)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--fg)] hover:border-[var(--bd-strong)]"
                  >
                    <BellPlus className="h-3.5 w-3.5 text-[var(--mut)]" />
                    Monitor
                  </button>
                  <Link
                    href={`/investigate?id=${entityReport.id}`}
                    className="case-btn-primary inline-flex items-center gap-1 rounded-md px-3 py-1.5 text-xs font-medium"
                  >
                    Open full dossier
                  </Link>
                </div>
              </div>
              {watchlistSavedMsg && <div className="text-xs text-[var(--grn)]">{watchlistSavedMsg}</div>}
            </div>

            <div className="case-card p-4 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-medium text-[var(--fg)]">
                <span className="inline-flex items-center gap-1.5">
                  <Filter className="h-3.5 w-3.5 text-[var(--mut)]" />
                  Flagged sources ({entityReport.top_flagged_creators.length})
                </span>
                <span className="text-[var(--mut)] font-normal">
                  {entityReport.counts.debunked_false_count} debunked ·{" "}
                  {entityReport.counts.suspected_deepfake_count} synthetic
                </span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 text-xs">
                {entityReport.top_flagged_creators.slice(0, 6).map((c, idx) => (
                  <a
                    key={idx}
                    href={c.sample_url}
                    target="_blank"
                    rel="noreferrer"
                    className="rounded-md border border-[var(--bd)] bg-[var(--sub)] p-2.5 hover:border-[var(--bd-strong)] flex items-center justify-between gap-2 min-w-0"
                  >
                    <div className="min-w-0">
                      <div className="font-medium text-[var(--fg)] truncate">{c.creator}</div>
                      <div className="text-[11px] text-[var(--mut)]">
                        {c.platform} · {c.flagged_posts}/{c.total_posts} flagged
                      </div>
                    </div>
                    <ExternalLink className="h-3.5 w-3.5 text-[var(--mut)] shrink-0" />
                  </a>
                ))}
              </div>
            </div>
          </div>
        ) : activeView === "cyber" && cyberReport ? (
          <div className="case-card p-5 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="min-w-0">
                <h2 className="text-base font-semibold text-[var(--fg)] m-0">{cyberReport.verdict_label}</h2>
                <p className="text-xs text-[var(--mut)] m-0 mt-1">{cyberReport.executive_summary}</p>
              </div>
              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <StatusPill
                  tone={cyberReport.risk_score >= 65 ? "danger" : cyberReport.risk_score >= 30 ? "warn" : "ok"}
                  className="case-mono"
                >
                  Risk {cyberReport.risk_score.toFixed(0)}/100
                </StatusPill>
                <a
                  href={getCyberHuntStixUrl(cyberReport.id)}
                  target="_blank"
                  rel="noreferrer"
                  className="case-btn-primary rounded-md px-3 py-1.5 text-xs font-medium"
                >
                  Export STIX 2.1
                </a>
                <Link
                  href={`/hunt?id=${cyberReport.id}`}
                  className="rounded-md border border-[var(--bd)] px-3 py-1.5 text-xs font-medium text-[var(--fg)]"
                >
                  Full dossier
                </Link>
              </div>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}

export default function HomePage() {
  return (
    <Suspense fallback={<div className="py-12 text-center text-sm text-[var(--mut)]">Loading...</div>}>
      <NewInvestigationWorkspace />
    </Suspense>
  );
}
