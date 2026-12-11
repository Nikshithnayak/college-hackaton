"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertCircle,
  BellPlus,
  Bot,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Filter,
  Loader2,
  MessageSquareWarning,
  Scale,
  Search,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
  Users
} from "lucide-react";
import { AgentConsensusGrid } from "@/components/redesign/AgentConsensusGrid";
import {
  MetricTile,
  PageHeader,
  SegmentedTabs,
  StatusPill,
  type SemanticTone
} from "@/components/ui/WorkbenchPrimitives";
import {
  createWatchlist,
  disambiguateTarget,
  fetchInvestigationDetail,
  fetchInvestigations,
  startTargetInvestigation,
  submitUrlAnalysis,
  subscribeJobEvents
} from "@/lib/api";
import type {
  EntityCandidate,
  HarvestedPost,
  InvestigationReport,
  InvestigationSummary,
  JobStatusResponse
} from "@/lib/types";

type InvestigateTab = "consensus" | "debate" | "posts";

function getClassificationTone(cls: string): SemanticTone {
  if (cls === "Debunked / False Claim" || cls === "Suspected Synthetic / Deepfake Media") return "danger";
  if (cls === "Unverified Viral / Misleading Narrative") return "warn";
  return "ok";
}

function getStanceTone(stance: string): SemanticTone {
  const s = stance.toLowerCase();
  if (s.includes("disinformation") || s.includes("deepfake") || s.includes("targeted")) return "danger";
  if (s.includes("authentic") || s.includes("verified")) return "ok";
  return "warn";
}

function InvestigateWorkspace() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const requestedId = searchParams.get("id") || undefined;

  const [queryName, setQueryName] = useState("");
  const [contextHint, setContextHint] = useState("");
  const [sweepDepth, setSweepDepth] = useState<"fast" | "deep">("fast");

  const [disambiguating, setDisambiguating] = useState(false);
  const [candidates, setCandidates] = useState<EntityCandidate[]>([]);
  const [selectedQid, setSelectedQid] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [activeJob, setActiveJob] = useState<JobStatusResponse | null>(null);
  const [recentList, setRecentList] = useState<InvestigationSummary[]>([]);
  const [report, setReport] = useState<InvestigationReport | null>(null);
  const [dossierTab, setDossierTab] = useState<InvestigateTab>("consensus");
  const [showQueries, setShowQueries] = useState(false);
  const [debateRoundFilter, setDebateRoundFilter] = useState<number | "all">("all");
  const [postClassFilter, setPostClassFilter] = useState<string>("All");
  const [auditingPostId, setAuditingPostId] = useState<string | null>(null);
  const [monitorMsg, setMonitorMsg] = useState<string | null>(null);

  const refreshSaved = useCallback(async (selectInvId?: string) => {
    try {
      const list = await fetchInvestigations(12);
      setRecentList(list);
      const target = selectInvId || list[0]?.id;
      if (target) {
        const detail = await fetchInvestigationDetail(target);
        setReport(detail);
      }
    } catch {
      // ignore offline
    }
  }, []);

  useEffect(() => {
    refreshSaved(requestedId);
  }, [refreshSaved, requestedId]);

  const activeJobId = activeJob?.job_id;
  const activeJobStatus = activeJob?.status;

  useEffect(() => {
    if (!activeJobId) return;
    if (activeJobStatus === "completed" || activeJobStatus === "failed") return;
    const unsub = subscribeJobEvents(
      activeJobId,
      (latest) => {
        setActiveJob(latest);
        if (latest.status === "completed" && latest.report_id) {
          refreshSaved(latest.report_id);
        } else if (latest.status === "failed" && latest.error_message) {
          setErrorMsg(latest.error_message);
        }
      },
      (err) => setErrorMsg(err)
    );
    return () => unsub();
  }, [activeJobId, activeJobStatus, refreshSaved]);

  async function handleDisambiguate(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    if (queryName.trim().length < 2) {
      setErrorMsg("Enter at least 2 characters for the person or subject name.");
      return;
    }
    setDisambiguating(true);
    setCandidates([]);
    setSelectedQid(null);
    try {
      const res = await disambiguateTarget(queryName, contextHint);
      setCandidates(res.candidates);
      if (res.candidates[0]) setSelectedQid(res.candidates[0].qid);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to query Wikidata candidates.");
    } finally {
      setDisambiguating(false);
    }
  }

  async function handleLaunchInvestigation(qidOverride?: string) {
    setErrorMsg(null);
    if (queryName.trim().length < 2) {
      setErrorMsg("Enter a target name first.");
      return;
    }
    setStarting(true);
    try {
      const res = await startTargetInvestigation({
        query_name: queryName.trim(),
        context_hint: contextHint.trim() || null,
        selected_qid: qidOverride ?? selectedQid,
        sweep_depth: sweepDepth
      });
      setActiveJob({
        job_id: res.job_id,
        status: "queued",
        current_step: "Locking entity and harvesting cross-platform evidence",
        progress_pct: 5,
        updated_at: ""
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to start target investigation.");
    } finally {
      setStarting(false);
    }
  }

  async function handleDeepAuditPost(post: HarvestedPost) {
    setAuditingPostId(post.id);
    try {
      const res = await submitUrlAnalysis({ url: post.url, caption: post.title });
      router.push(`/?job=${encodeURIComponent(res.job_id)}`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Unable to start deep Casefile audit.");
      setAuditingPostId(null);
    }
  }

  const visibleTurns = (report?.debate_transcript || []).filter((t) =>
    debateRoundFilter === "all" ? true : t.round_num === debateRoundFilter
  );
  const visiblePosts = (report?.harvested_posts || []).filter((p) =>
    postClassFilter === "All" ? true : p.classification === postClassFilter
  );

  return (
    <div className="space-y-5 min-w-0">
      <PageHeader
        eyebrow="Entity Disambiguation · Agent-Reach"
        title="Target Watch"
        description="Lock onto a verified Wikidata entity ID to eliminate same-name collisions, attribute misinformation creators, and run a 6-analyst debate."
        actions={
          <StatusPill tone="neutral" className="case-mono">
            Wikidata QID · 6-Agent Council
          </StatusPill>
        }
      />

      {/* Search & Entity Lock Intake */}
      <form onSubmit={handleDisambiguate} className="case-card p-5 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-[1.2fr_1fr_auto] gap-3 items-end">
          <div className="min-w-0">
            <label htmlFor="target-name" className="block text-xs font-medium text-[var(--mut)] mb-1">
              Person or public subject
            </label>
            <input
              id="target-name"
              type="text"
              value={queryName}
              onChange={(e) => setQueryName(e.target.value)}
              placeholder="Rahul Gandhi, Michael Jordan, or a public figure"
              className="w-full rounded-lg border border-[var(--bd)] bg-[var(--sub)] px-3 py-2 text-xs sm:text-sm text-[var(--fg)] focus:border-[var(--acc)] focus:outline-none"
            />
          </div>

          <div className="min-w-0">
            <label htmlFor="context-hint" className="block text-xs font-medium text-[var(--mut)] mb-1">
              Role, organization, or country (optional)
            </label>
            <input
              id="context-hint"
              type="text"
              value={contextHint}
              onChange={(e) => setContextHint(e.target.value)}
              placeholder="Indian politician, basketball player, university"
              className="w-full rounded-lg border border-[var(--bd)] bg-[var(--sub)] px-3 py-2 text-xs sm:text-sm text-[var(--fg)] focus:border-[var(--acc)] focus:outline-none"
            />
          </div>

          <div className="inline-flex rounded-md border border-[var(--bd)] bg-[var(--sub)] p-0.5 text-xs font-medium shrink-0">
            <button
              type="button"
              onClick={() => setSweepDepth("fast")}
              aria-pressed={sweepDepth === "fast"}
              className={`cursor-pointer rounded px-2.5 py-1.5 transition-colors ${
                sweepDepth === "fast" ? "bg-[var(--ink)] text-[var(--bg)]" : "text-[var(--mut)] hover:text-[var(--fg)]"
              }`}
            >
              Standard
            </button>
            <button
              type="button"
              onClick={() => setSweepDepth("deep")}
              aria-pressed={sweepDepth === "deep"}
              className={`cursor-pointer rounded px-2.5 py-1.5 transition-colors ${
                sweepDepth === "deep" ? "bg-[var(--ink)] text-[var(--bg)]" : "text-[var(--mut)] hover:text-[var(--fg)]"
              }`}
            >
              Deep + Visual ML
            </button>
          </div>
        </div>

        {errorMsg && (
          <div role="alert" className="flex items-center gap-2 rounded-lg border border-[var(--red)] bg-[var(--red-soft)] p-2.5 text-xs text-[var(--red)]">
            <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{errorMsg}</span>
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          <button
            type="submit"
            disabled={disambiguating}
            className="cursor-pointer inline-flex items-center gap-1.5 rounded-lg bg-[var(--ink)] px-4 py-2 text-xs sm:text-sm font-medium text-[var(--bg)] hover:opacity-90 disabled:opacity-50"
          >
            {disambiguating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Search className="h-3.5 w-3.5" />}
            {disambiguating ? "Matching Wikidata" : "1. Match Subject"}
          </button>

          <button
            type="button"
            disabled={starting}
            onClick={() => handleLaunchInvestigation(selectedQid || undefined)}
            className="cursor-pointer inline-flex items-center gap-1.5 rounded-lg border border-[var(--bd)] bg-[var(--card)] px-4 py-2 text-xs sm:text-sm font-medium text-[var(--fg)] hover:border-[var(--acc)] disabled:opacity-50"
          >
            {starting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Bot className="h-3.5 w-3.5 text-[var(--acc)]" />}
            {selectedQid ? `2. Sweep ${selectedQid}` : "Quick Sweep Top Match"}
          </button>
        </div>

        {candidates.length > 0 && (
          <div className="pt-3 border-t border-[var(--bd)] space-y-2.5">
            <div className="text-xs font-medium text-[var(--mut)]">
              Confirm intended Wikidata subject ({candidates.length} matches)
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {candidates.map((cand) => {
                const isSel = selectedQid === cand.qid;
                return (
                  <div
                    key={cand.qid}
                    className={`rounded-lg border p-3 flex flex-col justify-between gap-2.5 transition-colors ${
                      isSel ? "border-[var(--acc)] bg-[var(--sub)] ring-1 ring-[var(--acc)]" : "border-[var(--bd)] bg-[var(--card)]"
                    }`}
                  >
                    <div className="flex items-start gap-2.5 min-w-0">
                      {cand.thumbnail_url ? (
                        <img
                          src={cand.thumbnail_url}
                          alt={cand.label}
                          referrerPolicy="no-referrer"
                          className="h-11 w-11 rounded-md object-cover border border-[var(--bd)] shrink-0"
                        />
                      ) : (
                        <div className="h-11 w-11 rounded-md border border-[var(--bd)] bg-[var(--sub)] flex items-center justify-center shrink-0">
                          <UserCheck className="h-4 w-4 text-[var(--mut)]" aria-hidden="true" />
                        </div>
                      )}
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <span className="font-semibold text-xs text-[var(--fg)] truncate">{cand.label}</span>
                          <StatusPill tone="info" className="case-mono text-[10px]">
                            {cand.qid}
                          </StatusPill>
                        </div>
                        <p className="text-[11px] text-[var(--mut)] m-0 mt-0.5 line-clamp-2">
                          {cand.description || cand.occupations.join(", ") || "Public figure"}
                        </p>
                      </div>
                    </div>

                    <button
                      type="button"
                      disabled={starting}
                      onClick={() => {
                        setSelectedQid(cand.qid);
                        handleLaunchInvestigation(cand.qid);
                      }}
                      className="cursor-pointer w-full rounded-md bg-[var(--ink)] px-2.5 py-1.5 text-xs font-medium text-[var(--bg)] hover:opacity-90 disabled:opacity-50"
                    >
                      Launch Sweep ({cand.qid}) →
                    </button>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </form>

      {activeJob && activeJob.status !== "completed" && activeJob.status !== "failed" && (
        <div role="status" className="case-card border-[var(--acc)] p-4 space-y-2">
          <div className="flex items-center justify-between text-xs font-semibold gap-2">
            <span className="flex items-center gap-2 text-[var(--acc)] min-w-0">
              <Loader2 className="h-4 w-4 animate-spin shrink-0" />
              <span className="truncate">{activeJob.current_step}</span>
            </span>
            <span className="case-mono text-[var(--fg)] shrink-0">{activeJob.progress_pct}%</span>
          </div>
          <div className="h-1.5 w-full rounded-full bg-[var(--bd)] overflow-hidden">
            <div className="h-full bg-[var(--acc)] transition-all duration-300" style={{ width: `${activeJob.progress_pct}%` }} />
          </div>
        </div>
      )}

      {/* Archived Sweeps Switcher */}
      {recentList.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-medium text-[var(--mut)]">Archived sweeps:</span>
          {recentList.map((inv) => {
            const active = report?.id === inv.id;
            return (
              <button
                key={inv.id}
                type="button"
                onClick={() => fetchInvestigationDetail(inv.id).then(setReport)}
                className={`cursor-pointer rounded-md border px-2.5 py-1 font-medium transition-colors ${
                  active
                    ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                    : "border-[var(--bd)] bg-[var(--card)] text-[var(--fg)] hover:border-[var(--bd-strong)]"
                }`}
              >
                {inv.entity_label}{" "}
                <span className="case-mono text-[11px] opacity-75">({inv.flagged_creators_count} flagged)</span>
              </button>
            );
          })}
        </div>
      )}

      {report && (
        <div className="space-y-4 min-w-0">
          {/* Locked Subject Header */}
          <div className="case-card p-5 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="flex items-start gap-3.5 min-w-0">
                {report.locked_entity.thumbnail_url && (
                  <img
                    src={report.locked_entity.thumbnail_url}
                    alt={report.locked_entity.label}
                    referrerPolicy="no-referrer"
                    className="h-14 w-14 rounded-lg object-cover border border-[var(--bd)] shrink-0"
                  />
                )}
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-xl font-semibold m-0 text-[var(--fg)]">{report.locked_entity.label}</h2>
                    <StatusPill tone="info" className="case-mono">
                      Wikidata {report.locked_entity.qid}
                    </StatusPill>
                    {report.locked_entity.official_x_handle && (
                      <StatusPill tone="neutral" className="case-mono">
                        @{report.locked_entity.official_x_handle}
                      </StatusPill>
                    )}
                  </div>
                  <p className="text-xs sm:text-sm text-[var(--mut)] m-0">{report.locked_entity.description}</p>
                  <div className="flex flex-wrap items-center gap-2 pt-1 text-xs">
                    <StatusPill tone="ok">
                      <ShieldCheck className="h-3 w-3" />
                      {report.counts.entity_verified_items} entity-verified records
                    </StatusPill>
                    <StatusPill tone="neutral">
                      <Filter className="h-3 w-3" />
                      {report.counts.rejected_homonyms} homonyms excluded
                    </StatusPill>
                  </div>
                </div>
              </div>

              <div className="flex flex-col sm:items-end gap-2 shrink-0">
                <StatusPill tone={getStanceTone(report.final_verdict)} className="text-xs px-3 py-1 font-semibold">
                  {report.final_verdict} · {report.final_confidence.toFixed(0)}%
                </StatusPill>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={async () => {
                      try {
                        await createWatchlist({
                          watch_type: "target_qid",
                          target_query: report.locked_entity.label,
                          entity_qid: report.locked_entity.qid,
                          interval_minutes: 60
                        });
                        setMonitorMsg(`Scheduled 60m checks for ${report.locked_entity.label}.`);
                      } catch {
                        setMonitorMsg("Failed to add watchlist.");
                      }
                    }}
                    className="cursor-pointer inline-flex items-center gap-1.5 rounded-md border border-[var(--bd)] bg-[var(--sub)] px-2.5 py-1 text-xs font-medium text-[var(--fg)] hover:border-[var(--acc)]"
                  >
                    <BellPlus className="h-3.5 w-3.5 text-[var(--acc)]" />
                    Monitor 24/7
                  </button>
                </div>
                {monitorMsg && <span className="text-[11px] text-[var(--grn)]">{monitorMsg}</span>}
              </div>
            </div>

            <p className="text-xs sm:text-sm leading-relaxed text-[var(--fg-sec)] m-0 pt-3 border-t border-[var(--bd)]">
              {report.consensus_summary}
            </p>

            {report.anchored_queries.length > 0 && (
              <div>
                <button
                  type="button"
                  onClick={() => setShowQueries((v) => !v)}
                  className="cursor-pointer inline-flex items-center gap-1 text-xs font-medium text-[var(--mut)] hover:text-[var(--fg)]"
                >
                  {showQueries ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                  {showQueries ? "Hide anchored search queries" : `Inspect ${report.anchored_queries.length} anchored search queries`}
                </button>
                {showQueries && (
                  <div className="mt-2 case-mono text-[11px] text-[var(--mut)] bg-[var(--sub)] border border-[var(--bd)] rounded-lg p-2.5 break-words">
                    {report.anchored_queries.join("  |  ")}
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
            <MetricTile
              label="Flagged Accounts"
              value={`${report.counts.flagged_misinfo_creators_count} / ${report.counts.unique_creators_total}`}
              tone={report.counts.flagged_misinfo_creators_count > 0 ? "danger" : "neutral"}
            />
            <MetricTile
              label="Debunked Claims"
              value={report.counts.debunked_false_count}
              tone={report.counts.debunked_false_count > 0 ? "danger" : "neutral"}
            />
            <MetricTile
              label="Suspected Deepfakes"
              value={report.counts.suspected_deepfake_count}
              tone={report.counts.suspected_deepfake_count > 0 ? "warn" : "neutral"}
            />
            <MetricTile
              label="Unverified Viral"
              value={report.counts.unverified_viral_count}
              tone={report.counts.unverified_viral_count > 0 ? "warn" : "neutral"}
            />
            <MetricTile label="Verified Reporting" value={report.counts.verified_reporting_count} tone="ok" />
          </div>

          <SegmentedTabs
            activeTab={dossierTab}
            onChange={setDossierTab}
            ariaLabel="Target investigation sections"
            tabs={[
              { id: "consensus", label: "Consensus & Flagged Accounts", count: report.agent_analyses.length },
              { id: "debate", label: "6-Analyst Debate", count: report.debate_transcript.length },
              { id: "posts", label: "Collected Evidence", count: report.harvested_posts.length }
            ]}
          />

          {dossierTab === "consensus" && (
            <div className="space-y-4">
              {report.top_flagged_creators.length > 0 && (
                <div className="case-card overflow-hidden">
                  <div className="px-4 py-3 border-b border-[var(--bd)] flex items-center gap-2 text-xs font-semibold text-[var(--fg)]">
                    <Users className="h-4 w-4 text-[var(--acc)]" aria-hidden="true" />
                    Accounts &amp; Publishers Tied to Flagged Claims ({report.top_flagged_creators.length})
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full border-collapse text-left text-xs">
                      <thead>
                        <tr className="border-b border-[var(--bd)] bg-[var(--sub)] text-[var(--mut)] font-medium">
                          <th className="py-2 px-3">Account or Publisher</th>
                          <th className="py-2 px-3">Channel</th>
                          <th className="py-2 px-3">Flagged / Total</th>
                          <th className="py-2 px-3">Categories</th>
                          <th className="py-2 px-3 text-right">Evidence</th>
                        </tr>
                      </thead>
                      <tbody>
                        {report.top_flagged_creators.map((c, idx) => (
                          <tr key={idx} className="border-b border-[var(--bd)] last:border-b-0">
                            <td className="py-2.5 px-3 font-medium text-[var(--fg)]">{c.creator}</td>
                            <td className="py-2.5 px-3 case-mono text-[var(--mut)] uppercase">{c.platform}</td>
                            <td className="py-2.5 px-3 case-mono font-semibold text-[var(--red)]">
                              {c.flagged_posts} / {c.total_posts}
                            </td>
                            <td className="py-2.5 px-3 text-[var(--mut)]">{c.categories.join(", ")}</td>
                            <td className="py-2.5 px-3 text-right">
                              <a
                                href={c.sample_url}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 font-medium text-[var(--acc)] hover:underline"
                              >
                                View <ExternalLink className="h-3 w-3" />
                              </a>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              <div className="case-card p-4">
                <AgentConsensusGrid customAgents={report.agent_analyses} />
              </div>
            </div>
          )}

          {dossierTab === "debate" && (
            <div className="case-card p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="m-0 text-sm font-semibold text-[var(--fg)] flex items-center gap-2">
                  <Scale className="h-4 w-4 text-[var(--acc)]" aria-hidden="true" />
                  Adversarial Debate Transcript
                </h3>
                <div className="flex flex-wrap gap-1.5 text-xs">
                  {([["all", "All turns"], [1, "Round 1: Opening"], [2, "Round 2: Rebuttal"], [3, "Round 3: Ruling"]] as const).map(
                    ([val, lbl]) => (
                      <button
                        key={String(val)}
                        type="button"
                        onClick={() => setDebateRoundFilter(val)}
                        className={`cursor-pointer rounded-md border px-2.5 py-1 font-medium ${
                          debateRoundFilter === val
                            ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                            : "border-[var(--bd)] bg-[var(--sub)] text-[var(--mut)] hover:text-[var(--fg)]"
                        }`}
                      >
                        {lbl}
                      </button>
                    )
                  )}
                </div>
              </div>

              <div className="space-y-2.5">
                {visibleTurns.map((turn, idx) => (
                  <div
                    key={idx}
                    className={`rounded-lg border p-3.5 space-y-1.5 ${
                      turn.round_num === 3
                        ? "border-[var(--acc)]/50 bg-[var(--acc-soft)]"
                        : "border-[var(--bd)] bg-[var(--sub)]"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="font-semibold text-[var(--fg)]">
                        <span className="case-mono text-[var(--acc)] mr-1.5">R{turn.round_num}</span>
                        {turn.speaker}
                        {turn.target_agent && (
                          <span className="text-[var(--mut)] font-normal"> → {turn.target_agent}</span>
                        )}
                      </span>
                      <StatusPill tone={getStanceTone(turn.stance)}>{turn.stance}</StatusPill>
                    </div>
                    <p className="text-xs sm:text-sm text-[var(--fg)] m-0 leading-relaxed">{turn.argument}</p>
                  </div>
                ))}
              </div>

              {report.dissent_notes.length > 0 && (
                <div className="rounded-lg border border-[var(--amb)]/40 bg-[var(--amb-soft)] p-3 space-y-1 text-xs">
                  <div className="font-medium text-[var(--amb)] flex items-center gap-1.5">
                    <MessageSquareWarning className="h-3.5 w-3.5" aria-hidden="true" />
                    Minority Dissents
                  </div>
                  <ul className="m-0 pl-5 text-[var(--fg-sec)] space-y-1">
                    {report.dissent_notes.map((d, i) => (
                      <li key={i}>{d}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {dossierTab === "posts" && (
            <div className="case-card p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="m-0 text-sm font-semibold text-[var(--fg)]">
                  Collected Records ({visiblePosts.length})
                </h3>
                <div className="flex flex-wrap gap-1.5 text-xs">
                  {[
                    "All",
                    "Debunked / False Claim",
                    "Suspected Synthetic / Deepfake Media",
                    "Unverified Viral / Misleading Narrative",
                    "Verified / Primary Reporting"
                  ].map((cls) => (
                    <button
                      key={cls}
                      type="button"
                      onClick={() => setPostClassFilter(cls)}
                      className={`cursor-pointer rounded-md border px-2.5 py-1 font-medium ${
                        postClassFilter === cls
                          ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                          : "border-[var(--bd)] bg-[var(--sub)] text-[var(--mut)] hover:text-[var(--fg)]"
                      }`}
                    >
                      {cls === "All" ? "All items" : cls}
                    </button>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {visiblePosts.map((post) => (
                  <div
                    key={post.id}
                    className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-3.5 flex flex-col justify-between gap-2.5 min-w-0"
                  >
                    <div className="space-y-1.5 min-w-0">
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <StatusPill tone={getClassificationTone(post.classification)}>
                          {post.classification}
                        </StatusPill>
                        <span className="case-mono text-[11px] text-[var(--mut)] uppercase truncate max-w-[160px]">
                          {post.platform} · {post.creator}
                        </span>
                      </div>
                      <h4 className="text-xs sm:text-sm font-semibold text-[var(--fg)] m-0 leading-snug break-words">
                        {post.title}
                      </h4>
                      {post.snippet && (
                        <p className="text-xs text-[var(--mut)] m-0 line-clamp-2">{post.snippet}</p>
                      )}
                      <div className="case-mono flex flex-wrap gap-2 text-[11px] text-[var(--mut)]">
                        <span>Match: {(post.entity_match_score * 100).toFixed(0)}%</span>
                        {post.media_fake_probability !== null && post.media_fake_probability !== undefined && (
                          <span className="text-[var(--amb)]">
                            Vision ML: {(post.media_fake_probability * 100).toFixed(0)}%
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center justify-between gap-2 pt-2 border-t border-[var(--bd)]">
                      <a
                        href={post.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-xs font-medium text-[var(--acc)] hover:underline"
                      >
                        Source <ExternalLink className="h-3 w-3" aria-hidden="true" />
                      </a>
                      <button
                        type="button"
                        disabled={auditingPostId === post.id}
                        onClick={() => handleDeepAuditPost(post)}
                        className="cursor-pointer inline-flex items-center gap-1 rounded-md bg-[var(--ink)] px-2.5 py-1 text-xs font-medium text-[var(--bg)] hover:opacity-90 disabled:opacity-50"
                      >
                        {auditingPostId === post.id ? (
                          <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                        ) : (
                          <ShieldAlert className="h-3 w-3" aria-hidden="true" />
                        )}
                        Deep Audit
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function InvestigatePage() {
  return (
    <Suspense fallback={<div className="py-12 text-center text-sm text-[var(--mut)]">Loading Target Watch</div>}>
      <InvestigateWorkspace />
    </Suspense>
  );
}
