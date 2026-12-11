"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Activity,
  BellPlus,
  Check,
  ExternalLink,
  Loader2,
  Play,
  Radio,
  Search,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  UserCheck
} from "lucide-react";
import { AnalysisProgressCard } from "@/components/AnalysisProgressCard";
import { LiveRadarGrid } from "@/components/LiveRadarGrid";
import {
  PageHeader,
  SegmentedTabs,
  StatusPill
} from "@/components/ui/WorkbenchPrimitives";
import {
  ackThreatAlert,
  createWatchlist,
  deleteWatchlist,
  disambiguateTarget,
  fetchThreatAlerts,
  fetchWatchlists,
  getCyberHuntStixUrl,
  runCyberHunt,
  triggerWatchlistRun
} from "@/lib/api";
import type {
  CyberHuntReport,
  EntityCandidate,
  ThreatAlertItem,
  WatchlistItem
} from "@/lib/types";

type RadarTab = "feed" | "watchlists" | "target" | "hunt";

function RadarHubInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialTabParam = (searchParams.get("tab") as RadarTab) || "feed";
  const initialQParam = searchParams.get("q") || "";

  const [tab, setTab] = useState<RadarTab>(
    ["feed", "watchlists", "target", "hunt"].includes(initialTabParam) ? initialTabParam : "feed"
  );
  const [activeJobId, setActiveJobId] = useState<string | null>(null);

  const [watchlists, setWatchlists] = useState<WatchlistItem[]>([]);
  const [alerts, setAlerts] = useState<ThreatAlertItem[]>([]);
  const [wlType, setWlType] = useState<"domain_brand" | "target_qid">("domain_brand");
  const [wlQuery, setWlQuery] = useState("");
  const [wlInterval, setWlInterval] = useState(60);
  const [wlBusy, setWlBusy] = useState(false);
  const [wlStatus, setWlStatus] = useState<string | null>(null);

  const [entityQuery, setEntityQuery] = useState("");
  const [entityContext, setEntityContext] = useState("");
  const [entityCands, setEntityCands] = useState<EntityCandidate[]>([]);
  const [entityBusy, setEntityBusy] = useState(false);

  const [huntQuery, setHuntQuery] = useState(initialQParam);
  const [huntBusy, setHuntBusy] = useState(false);
  const [huntResult, setHuntResult] = useState<CyberHuntReport | null>(null);
  const [huntErr, setHuntErr] = useState<string | null>(null);

  const loadMonitorData = async () => {
    try {
      const [wList, aList] = await Promise.all([fetchWatchlists(), fetchThreatAlerts(false)]);
      setWatchlists(wList);
      setAlerts(aList);
    } catch {
      // ignore offline
    }
  };

  useEffect(() => {
    loadMonitorData();
  }, []);

  useEffect(() => {
    if (["feed", "watchlists", "target", "hunt"].includes(initialTabParam)) {
      setTab(initialTabParam);
    }
    if (initialQParam) {
      setHuntQuery(initialQParam);
    }
  }, [initialTabParam, initialQParam]);

  async function handleCreateWatchlist(e: React.FormEvent) {
    e.preventDefault();
    if (!wlQuery.trim()) return;
    setWlBusy(true);
    setWlStatus(null);
    try {
      await createWatchlist({
        watch_type: wlType,
        target_query: wlQuery.trim(),
        interval_minutes: wlInterval
      });
      setWlQuery("");
      await loadMonitorData();
      setWlStatus("Monitor added to 24/7 schedule.");
    } catch (err) {
      setWlStatus(err instanceof Error ? err.message : "Failed to save monitor.");
    } finally {
      setWlBusy(false);
    }
  }

  async function handleQuickEntityLookup(e: React.FormEvent) {
    e.preventDefault();
    if (!entityQuery.trim()) return;
    setEntityBusy(true);
    try {
      const res = await disambiguateTarget(entityQuery.trim(), entityContext.trim() || undefined);
      setEntityCands(res.candidates);
    } finally {
      setEntityBusy(false);
    }
  }

  async function handleQuickCyberRun(e: React.FormEvent) {
    e.preventDefault();
    if (!huntQuery.trim()) return;
    setHuntBusy(true);
    setHuntErr(null);
    try {
      const res = await runCyberHunt({
        target_input: huntQuery.trim(),
        include_typosquats: true,
        run_agent_debate: true
      });
      setHuntResult(res);
    } catch (err) {
      setHuntErr(err instanceof Error ? err.message : "Security check failed.");
    } finally {
      setHuntBusy(false);
    }
  }

  return (
    <div className="space-y-5 min-w-0">
      <PageHeader
        eyebrow="Continuous Intelligence"
        title="Live Radar & Watchlists"
        description="Track fact-check debunks and unverified viral narratives, configure 24/7 monitors, or run fast entity and IOC lookups."
      />

      <SegmentedTabs
        activeTab={tab}
        onChange={setTab}
        ariaLabel="Radar workspaces"
        tabs={[
          { id: "feed", label: "Trending Fact-Checks", icon: <Radio className="h-3.5 w-3.5" aria-hidden="true" /> },
          {
            id: "watchlists",
            label: "24/7 Watchlists & Alerts",
            count: alerts.filter((a) => !a.acknowledged).length,
            icon: <Activity className="h-3.5 w-3.5" aria-hidden="true" />
          },
          { id: "target", label: "Quick Entity Match", icon: <UserCheck className="h-3.5 w-3.5" aria-hidden="true" /> },
          { id: "hunt", label: "Quick IOC Check", icon: <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" /> }
        ]}
      />

      {activeJobId && (
        <AnalysisProgressCard
          jobId={activeJobId}
          onClear={() => setActiveJobId(null)}
          onCompleted={(reportId) => {
            setActiveJobId(null);
            router.push(`/report/${reportId}`);
          }}
        />
      )}

      {tab === "feed" && (
        <LiveRadarGrid
          onJobStarted={(jobId) => setActiveJobId(jobId)}
          onSelectReport={(reportId) => router.push(`/report/${reportId}`)}
        />
      )}

      {tab === "watchlists" && (
        <div className="space-y-4">
          <form onSubmit={handleCreateWatchlist} className="case-card p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-[var(--fg)] m-0">Create Automated Monitor</h2>
              {wlStatus && (
                <span className="text-xs text-[var(--grn)] inline-flex items-center gap-1">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {wlStatus}
                </span>
              )}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-[190px_1fr_110px_auto] gap-2.5 items-end text-xs">
              <div>
                <label htmlFor="radar-wl-type" className="block font-medium text-[var(--mut)] mb-1">Monitor Type</label>
                <select
                  id="radar-wl-type"
                  name="radarWatchType"
                  value={wlType}
                  onChange={(e) => setWlType(e.target.value as "domain_brand" | "target_qid")}
                  className="w-full rounded-lg border border-[var(--bd)] bg-[var(--sub)] px-2.5 py-2 text-[var(--fg)]"
                >
                  <option value="domain_brand">Domain / Brand Lookalikes</option>
                  <option value="target_qid">Public Figure / Entity</option>
                </select>
              </div>
              <div>
                <label htmlFor="radar-wl-query" className="block font-medium text-[var(--mut)] mb-1">Domain or Subject Name</label>
                <input
                  id="radar-wl-query"
                  name="radarWatchQuery"
                  type="text"
                  value={wlQuery}
                  onChange={(e) => setWlQuery(e.target.value)}
                  placeholder={wlType === "domain_brand" ? "example.com" : "Rahul Gandhi"}
                  className="w-full rounded-lg border border-[var(--bd)] bg-[var(--sub)] px-3 py-2 text-[var(--fg)]"
                />
              </div>
              <div>
                <label htmlFor="radar-wl-interval" className="block font-medium text-[var(--mut)] mb-1">Interval (min)</label>
                <input
                  id="radar-wl-interval"
                  name="radarWatchInterval"
                  type="number"
                  min={5}
                  max={1440}
                  value={wlInterval}
                  onChange={(e) => setWlInterval(Number(e.target.value))}
                  className="case-mono w-full rounded-lg border border-[var(--bd)] bg-[var(--sub)] px-2.5 py-2 text-[var(--fg)]"
                />
              </div>
              <button
                type="submit"
                disabled={wlBusy || !wlQuery.trim()}
                className="cursor-pointer inline-flex items-center justify-center gap-1.5 rounded-lg bg-[var(--ink)] px-4 py-2 font-medium text-[var(--bg)] disabled:opacity-50"
              >
                <BellPlus className="h-3.5 w-3.5" />
                Add Monitor
              </button>
            </div>
          </form>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="case-card p-4 space-y-3 min-w-0">
              <h2 className="text-sm font-semibold text-[var(--fg)] m-0">
                Active Watchlists ({watchlists.length})
              </h2>
              {watchlists.length === 0 ? (
                <p className="text-xs text-[var(--mut)] m-0">No watchlists configured yet.</p>
              ) : (
                <div className="space-y-2">
                  {watchlists.map((w) => (
                    <div
                      key={w.id}
                      className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-3 flex items-center justify-between gap-2 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="font-semibold text-[var(--fg)] truncate">{w.target_query}</div>
                        <div className="case-mono text-[11px] text-[var(--mut)]">
                          {w.watch_type} · every {w.interval_minutes}m
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          onClick={async () => {
                            await triggerWatchlistRun(w.id);
                            await loadMonitorData();
                          }}
                          className="cursor-pointer rounded-md border border-[var(--bd)] bg-[var(--card)] px-2.5 py-1 hover:border-[var(--acc)] inline-flex items-center gap-1"
                        >
                          <Play className="h-3 w-3 text-[var(--acc)]" /> Run
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            await deleteWatchlist(w.id);
                            await loadMonitorData();
                          }}
                          aria-label="Delete watchlist"
                          className="cursor-pointer rounded-md border border-[var(--bd)] bg-[var(--card)] p-1 text-[var(--red)] hover:border-[var(--red)]"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="case-card p-4 space-y-3 min-w-0">
              <h2 className="text-sm font-semibold text-[var(--fg)] m-0">Alert Log ({alerts.length})</h2>
              {alerts.length === 0 ? (
                <p className="text-xs text-[var(--mut)] m-0">No alerts triggered yet.</p>
              ) : (
                <div className="space-y-2 max-h-80 overflow-y-auto">
                  {alerts.map((al) => (
                    <div
                      key={al.id}
                      className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-3 space-y-1 text-xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className={al.severity === "high" ? "font-semibold text-[var(--red)]" : "font-semibold text-[var(--amb)]"}>
                          {al.title}
                        </span>
                        {!al.acknowledged && (
                          <button
                            type="button"
                            onClick={async () => {
                              await ackThreatAlert(al.id);
                              await loadMonitorData();
                            }}
                            className="cursor-pointer inline-flex items-center gap-1 rounded border border-[var(--bd)] bg-[var(--card)] px-1.5 py-0.5 text-[11px]"
                          >
                            <Check className="h-3 w-3" /> Ack
                          </button>
                        )}
                      </div>
                      <p className="m-0 text-[var(--mut)]">{al.summary}</p>
                      {al.evidence_url && (
                        <a href={al.evidence_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[var(--acc)] hover:underline">
                          Evidence link <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {tab === "target" && (
        <div className="case-card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-[var(--fg)] m-0">Quick Entity Disambiguation</h2>
              <p className="text-xs text-[var(--mut)] m-0 mt-0.5">
                Match a specific Wikidata subject before running an evidence-led misinformation review.
              </p>
            </div>
            <Link href="/investigate" className="text-xs font-medium text-[var(--acc)] hover:underline">
              Open Target Watch Workspace →
            </Link>
          </div>

          <form onSubmit={handleQuickEntityLookup} className="grid grid-cols-1 sm:grid-cols-[1fr_1fr_auto] gap-2.5 text-xs">
            <input
              id="radar-entity-query"
              name="radarEntityQuery"
              type="text"
              aria-label="Person or organization name"
              value={entityQuery}
              onChange={(e) => setEntityQuery(e.target.value)}
              placeholder="Person or organization name"
              className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] px-3 py-2 text-[var(--fg)]"
            />
            <input
              id="radar-entity-context"
              name="radarEntityContext"
              type="text"
              aria-label="Role or region optional"
              value={entityContext}
              onChange={(e) => setEntityContext(e.target.value)}
              placeholder="Role or region (optional)"
              className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] px-3 py-2 text-[var(--fg)]"
            />
            <button
              type="submit"
              disabled={entityBusy}
              className="cursor-pointer inline-flex items-center justify-center gap-1.5 rounded-lg bg-[var(--ink)] px-4 py-2 font-medium text-[var(--bg)]"
            >
              {entityBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Search className="h-3.5 w-3.5" />}
              Match Subject
            </button>
          </form>

          {entityCands.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {entityCands.map((c) => (
                <div key={c.qid} className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-3 space-y-2 text-xs">
                  <div className="font-semibold text-[var(--fg)]">{c.label}</div>
                  <p className="m-0 text-[var(--mut)] line-clamp-2">{c.description}</p>
                  <div className="flex items-center justify-between pt-1">
                    <StatusPill tone="info" className="case-mono">{c.qid}</StatusPill>
                    <Link href="/investigate" className="text-[var(--acc)] font-medium hover:underline">
                      Open in Target Watch →
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === "hunt" && (
        <div className="case-card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-[var(--fg)] m-0">Quick Link, Domain &amp; IOC Security Check</h2>
              <p className="text-xs text-[var(--mut)] m-0 mt-0.5">
                Inspect domain registration age, certificates, resolving lookalike domains, YARA rules, and threat feeds.
              </p>
            </div>
            <Link href="/hunt" className="text-xs font-medium text-[var(--acc)] hover:underline">
              Open Cyber Hunt Workspace →
            </Link>
          </div>

          <form onSubmit={handleQuickCyberRun} className="space-y-2.5">
            <textarea
              id="radar-hunt-query"
              name="radarHuntQuery"
              rows={3}
              aria-label="Suspicious link, domain, IP, hash, CVE, or phishing message"
              value={huntQuery}
              onChange={(e) => setHuntQuery(e.target.value)}
              placeholder="Paste suspicious link, domain, IP, hash, CVE, or full phishing message"
              className="case-mono w-full rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-3 text-xs text-[var(--fg)]"
            />
            {huntErr && <div className="text-xs text-[var(--red)]">{huntErr}</div>}
            <button
              type="submit"
              disabled={huntBusy || !huntQuery.trim()}
              className="cursor-pointer inline-flex items-center gap-1.5 rounded-lg bg-[var(--ink)] px-4 py-2 text-xs font-medium text-[var(--bg)] disabled:opacity-50"
            >
              {huntBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ShieldAlert className="h-3.5 w-3.5" />}
              {huntBusy ? "Running Security Audit" : "Run Security Audit"}
            </button>
          </form>

          {huntResult && (
            <div className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-4 space-y-2 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <strong className="text-sm text-[var(--fg)]">{huntResult.verdict_label}</strong>
                <div className="flex items-center gap-2">
                  <StatusPill
                    tone={huntResult.risk_score >= 65 ? "danger" : huntResult.risk_score >= 30 ? "warn" : "ok"}
                    className="case-mono"
                  >
                    Risk {huntResult.risk_score.toFixed(0)}/100
                  </StatusPill>
                  <a
                    href={getCyberHuntStixUrl(huntResult.id)}
                    target="_blank"
                    rel="noreferrer"
                    className="rounded-md border border-[var(--bd)] bg-[var(--card)] px-2.5 py-1 font-medium text-[var(--fg)] hover:border-[var(--acc)]"
                  >
                    Export STIX 2.1
                  </a>
                  <Link
                    href={`/hunt?id=${huntResult.id}`}
                    className="rounded-md bg-[var(--ink)] px-2.5 py-1 font-medium text-[var(--bg)]"
                  >
                    Open Full Audit
                  </Link>
                </div>
              </div>
              <p className="m-0 text-[var(--mut)]">{huntResult.executive_summary}</p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function RadarHubPage() {
  return (
    <Suspense fallback={<div className="py-12 text-center text-sm text-[var(--mut)]">Loading Live Radar</div>}>
      <RadarHubInner />
    </Suspense>
  );
}
