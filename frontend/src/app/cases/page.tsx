"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  AlertCircle,
  CheckCircle2,
  ExternalLink,
  FileAudio,
  FileImage,
  FileText,
  FileVideo,
  LayoutGrid,
  List,
  Lock,
  Search
} from "lucide-react";
import {
  MetricTile,
  PageHeader,
  SegmentedTabs,
  StatusPill,
  formatShortDate,
  getScoreRate,
  parseSubmittedContext
} from "@/components/ui/WorkbenchPrimitives";
import {
  fetchCorpusStats,
  fetchCyberHunts,
  fetchInvestigations,
  fetchRecentReports,
  getApiBase,
  verifyLedgerIntegrity
} from "@/lib/api";
import type {
  CorpusStats,
  CyberHuntSummary,
  InvestigationSummary,
  LedgerVerifyResult,
  ReportSummary
} from "@/lib/types";

type LibraryTab = "media" | "entities" | "cyber";

function getVerdictTone(stamp?: string | null, label?: string | null) {
  const s = `${stamp || ""} ${label || ""}`.toUpperCase();
  if (s.includes("MANIPULATION") || s.includes("COMPOUND") || s.includes("SYNTHETIC") || s.includes("REFUTED") || s.includes("FAKE")) {
    return "danger" as const;
  }
  if (s.includes("SUPPORTED") || s.includes("NO MANIPULATION") || s.includes("VERIFIED AUTHENTIC")) {
    return "ok" as const;
  }
  return "warn" as const;
}

function getModalityIcon(modality: string) {
  if (modality === "video") return <FileVideo className="h-3.5 w-3.5 text-[var(--acc)]" aria-hidden="true" />;
  if (modality === "audio") return <FileAudio className="h-3.5 w-3.5 text-[var(--acc)]" aria-hidden="true" />;
  if (modality === "image") return <FileImage className="h-3.5 w-3.5 text-[var(--acc)]" aria-hidden="true" />;
  return <FileText className="h-3.5 w-3.5 text-[var(--acc)]" aria-hidden="true" />;
}

function CaseLibraryInner() {
  const searchParams = useSearchParams();
  const initialQuery = searchParams.get("q") || "";

  const [tab, setTab] = useState<LibraryTab>("media");
  const [viewMode, setViewMode] = useState<"table" | "grid">("table");
  const [query, setQuery] = useState(initialQuery);
  const [verdict, setVerdict] = useState("All");
  const [reports, setReports] = useState<ReportSummary[]>([]);
  const [investigations, setInvestigations] = useState<InvestigationSummary[]>([]);
  const [hunts, setHunts] = useState<CyberHuntSummary[]>([]);
  const [stats, setStats] = useState<CorpusStats | null>(null);
  const [ledger, setLedger] = useState<LedgerVerifyResult | null>(null);
  const [verifyingLedger, setVerifyingLedger] = useState(false);

  const apiBase = getApiBase();

  useEffect(() => {
    setQuery(initialQuery);
  }, [initialQuery]);

  const loadLibrary = useCallback(
    async (qVal = query, vVal = verdict) => {
      try {
        const [repList, corp, invList, huntList] = await Promise.all([
          fetchRecentReports(50, qVal, vVal),
          fetchCorpusStats().catch(() => null),
          fetchInvestigations(25).catch(() => []),
          fetchCyberHunts(25).catch(() => [])
        ]);
        setReports(repList);
        setInvestigations(invList);
        setHunts(huntList);
        if (corp) {
          setStats(corp);
          setLedger(corp.ledger);
        }
      } catch {
        // ignore transient offline error
      }
    },
    [query, verdict]
  );

  useEffect(() => {
    loadLibrary(query, verdict);
  }, [loadLibrary, query, verdict]);

  async function handleAuditLedger() {
    setVerifyingLedger(true);
    try {
      setLedger(await verifyLedgerIntegrity());
    } finally {
      setVerifyingLedger(false);
    }
  }

  return (
    <div className="space-y-5 min-w-0">
      <PageHeader
        eyebrow="Archive & Cryptographic Ledger"
        title="Case Library"
        description="Search saved forensic media dossiers, reopen entity misinformation sweeps, and audit SHA-256 chain integrity."
        actions={
          <button
            type="button"
            onClick={handleAuditLedger}
            disabled={verifyingLedger}
            className={`cursor-pointer inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
              ledger?.valid === false
                ? "border-[var(--red)] bg-[var(--red-soft)] text-[var(--red)]"
                : "border-[var(--grn)]/50 bg-[var(--grn-soft)] text-[var(--grn)]"
            }`}
          >
            {ledger?.valid === false ? (
              <AlertCircle className="h-3.5 w-3.5" />
            ) : ledger ? (
              <CheckCircle2 className="h-3.5 w-3.5" />
            ) : (
              <Lock className="h-3.5 w-3.5" />
            )}
            {verifyingLedger
              ? "Auditing SHA-256 Chain"
              : ledger?.valid === false
              ? `Chain Break at #${ledger.broken_at_seq}`
              : `SHA-256 Chain Valid (${ledger?.checked_entries ?? 0})`}
          </button>
        }
      />

      {/* Telemetry KPI Row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <MetricTile label="Media & Claim Dossiers" value={stats?.total_reports ?? reports.length} sub="Archived cases" />
        <MetricTile label="Perceptual dHashes" value={stats?.total_fingerprints ?? 0} sub="64-bit corpus index" tone="info" />
        <MetricTile label="Entity Investigations" value={investigations.length} sub="Wikidata-locked sweeps" />
        <MetricTile label="Security IOC Audits" value={hunts.length} sub="Domain, CVE & YARA logs" />
      </div>

      {/* Category Tabs */}
      <SegmentedTabs
        activeTab={tab}
        onChange={setTab}
        ariaLabel="Archive categories"
        tabs={[
          { id: "media", label: "Media & Claim Dossiers", count: reports.length },
          { id: "entities", label: "Entity Target Sweeps", count: investigations.length },
          { id: "cyber", label: "Security & IOC Audits", count: hunts.length }
        ]}
      />

      {tab === "media" && (
        <div className="space-y-4 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                loadLibrary(query, verdict);
              }}
              className="flex items-center gap-2 flex-1 min-w-[220px] max-w-md"
            >
              <div className="relative flex-1 min-w-0">
                <Search className="h-3.5 w-3.5 text-[var(--mut)] absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true" />
                <input
                  id="cases-search"
                  name="casesSearch"
                  type="search"
                  aria-label="Search saved case files"
                  value={query}
                  onChange={(e) => {
                    const val = e.target.value;
                    setQuery(val);
                    if (!val.trim()) loadLibrary("", verdict);
                  }}
                  placeholder="Search captions, transcripts, OCR, or domains"
                  className="w-full rounded-lg border border-[var(--bd)] bg-[var(--card)] pl-8 pr-3 py-1.5 text-xs text-[var(--fg)] focus:border-[var(--acc)] focus:outline-none"
                />
              </div>
              <button
                type="submit"
                className="cursor-pointer rounded-lg border border-[var(--bd)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--fg)] hover:border-[var(--bd-strong)] shrink-0"
              >
                Search
              </button>
            </form>

            <div className="flex flex-wrap items-center gap-2">
              <div className="flex flex-wrap gap-1 text-xs">
                {[
                  { id: "All", label: "All" },
                  { id: "Authentic", label: "Authentic" },
                  { id: "Synthetic", label: "AI / Deepfake" },
                  { id: "Out-of-Context", label: "Misleading" },
                  { id: "Inconclusive", label: "Inconclusive" }
                ].map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => {
                      setVerdict(opt.id);
                      loadLibrary(query, opt.id);
                    }}
                    className={`cursor-pointer rounded-md border px-2.5 py-1 font-medium transition-colors ${
                      verdict === opt.id
                        ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                        : "border-[var(--bd)] bg-[var(--card)] text-[var(--mut)] hover:text-[var(--fg)]"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>

              <div className="inline-flex rounded-md border border-[var(--bd)] bg-[var(--card)] p-0.5">
                <button
                  type="button"
                  onClick={() => setViewMode("table")}
                  aria-label="Table view"
                  aria-pressed={viewMode === "table"}
                  className={`cursor-pointer rounded p-1 ${
                    viewMode === "table" ? "bg-[var(--sub)] text-[var(--fg)]" : "text-[var(--mut)]"
                  }`}
                >
                  <List className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode("grid")}
                  aria-label="Card grid view"
                  aria-pressed={viewMode === "grid"}
                  className={`cursor-pointer rounded p-1 ${
                    viewMode === "grid" ? "bg-[var(--sub)] text-[var(--fg)]" : "text-[var(--mut)]"
                  }`}
                >
                  <LayoutGrid className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </div>

          {reports.length === 0 ? (
            <div className="case-card p-8 text-center text-sm text-[var(--mut)]">
              No saved case files match this search filter.
            </div>
          ) : viewMode === "table" ? (
            <div className="case-card overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--bd)] bg-[var(--sub)] text-[var(--mut)] font-medium">
                    <th className="py-2.5 px-3">Case ID</th>
                    <th className="py-2.5 px-3">Subject / Claim</th>
                    <th className="py-2.5 px-3">Modality</th>
                    <th className="py-2.5 px-3">Assessment</th>
                    <th className="py-2.5 px-3">Risk Rate</th>
                    <th className="py-2.5 px-3">Captured</th>
                    <th className="py-2.5 px-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {reports.map((rep) => {
                    const parsed = parseSubmittedContext(rep.input_caption);
                    const title = parsed.primaryClaim || `${rep.media_type} inspection`;
                    const thumb = rep.thumbnail_url
                      ? rep.thumbnail_url.replace(/^https?:\/\/(localhost|127\.0\.0\.1):8000/, apiBase)
                      : null;
                    return (
                      <tr
                        key={rep.id}
                        className="border-b border-[var(--bd)] last:border-b-0 hover:bg-[var(--sub)]/50 transition-colors"
                      >
                        <td className="py-2.5 px-3 case-mono font-medium text-[var(--fg)] whitespace-nowrap">
                          #{rep.id}
                        </td>
                        <td className="py-2.5 px-3 min-w-[240px] max-w-[420px]">
                          <div className="flex items-center gap-2.5">
                            {thumb ? (
                              <img
                                src={thumb}
                                alt=""
                                className="h-8 w-12 rounded border border-[var(--bd)] object-cover shrink-0"
                              />
                            ) : (
                              <div className="h-8 w-12 rounded border border-[var(--bd)] bg-[var(--sub)] flex items-center justify-center shrink-0">
                                {getModalityIcon(rep.media_type)}
                              </div>
                            )}
                            <span className="font-medium text-[var(--fg)] line-clamp-2">{title}</span>
                          </div>
                        </td>
                        <td className="py-2.5 px-3 capitalize text-[var(--mut)] whitespace-nowrap">
                          {rep.media_type}
                        </td>
                        <td className="py-2.5 px-3 whitespace-nowrap">
                          <StatusPill tone={getVerdictTone(rep.verdict_stamp, rep.verdict_label)}>{rep.verdict_label}</StatusPill>
                        </td>
                        <td className="py-2.5 px-3 whitespace-nowrap">
                          {(() => {
                            const primaryScore =
                              rep.media_authenticity_score !== null && rep.media_authenticity_score !== undefined
                                ? rep.media_authenticity_score
                                : rep.claim_veracity_score;
                            const rate = getScoreRate(primaryScore, "100");
                            return rate.pct !== null ? (
                              <StatusPill tone={rate.tone} className="case-mono">
                                {rate.pct}% · {rate.label}
                              </StatusPill>
                            ) : (
                              <span className="case-mono text-[var(--mut)]">—</span>
                            );
                          })()}
                        </td>
                        <td className="py-2.5 px-3 case-mono text-[var(--mut)] whitespace-nowrap">
                          {formatShortDate(rep.created_at)}
                        </td>
                        <td className="py-2.5 px-3 text-right whitespace-nowrap">
                          <Link
                            href={`/report/${rep.id}`}
                            className="inline-flex items-center gap-1 rounded-md border border-[var(--bd)] bg-[var(--card)] px-2.5 py-1 font-medium text-[var(--acc)] hover:border-[var(--acc)]"
                          >
                            Open Dossier
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
              {reports.map((rep) => {
                const parsed = parseSubmittedContext(rep.input_caption);
                const thumb = rep.thumbnail_url
                  ? rep.thumbnail_url.replace(/^https?:\/\/(localhost|127\.0\.0\.1):8000/, apiBase)
                  : null;
                return (
                  <Link
                    key={rep.id}
                    href={`/report/${rep.id}`}
                    className="case-card overflow-hidden flex flex-col justify-between hover:border-[var(--acc)] transition-colors"
                  >
                    <div>
                      {thumb ? (
                        <div className="h-32 w-full border-b border-[var(--bd)] bg-black/5 overflow-hidden">
                          <img src={thumb} alt="" className="h-full w-full object-cover" />
                        </div>
                      ) : (
                        <div className="h-14 px-4 border-b border-[var(--bd)] bg-[var(--sub)] flex items-center justify-between text-xs text-[var(--mut)]">
                          <span className="inline-flex items-center gap-1.5 capitalize">
                            {getModalityIcon(rep.media_type)} {rep.media_type}
                          </span>
                          <span className="case-mono">#{rep.id}</span>
                        </div>
                      )}

                      <div className="p-4 space-y-2">
                        <div className="flex items-center justify-between gap-2">
                          <StatusPill tone={getVerdictTone(rep.verdict_stamp, rep.verdict_label)}>{rep.verdict_label}</StatusPill>
                          {(() => {
                            const primaryScore =
                              rep.media_authenticity_score !== null && rep.media_authenticity_score !== undefined
                                ? rep.media_authenticity_score
                                : rep.claim_veracity_score;
                            const rate = getScoreRate(primaryScore, "100");
                            return rate.pct !== null ? (
                              <StatusPill tone={rate.tone} className="case-mono">
                                {rate.pct}%
                              </StatusPill>
                            ) : (
                              <span className="case-mono text-[11px] text-[var(--mut)]">#{rep.id}</span>
                            );
                          })()}
                        </div>
                        <h2 className="text-sm font-semibold text-[var(--fg)] line-clamp-2 m-0 leading-snug">
                          {parsed.primaryClaim || `${rep.media_type} inspection`}
                        </h2>
                      </div>
                    </div>

                    <div className="px-4 py-2.5 flex items-center justify-between text-[11px] text-[var(--mut)] border-t border-[var(--bd)] bg-[var(--sub)]/40">
                      <span className="capitalize">{rep.media_type}</span>
                      <span className="case-mono">{formatShortDate(rep.created_at)}</span>
                    </div>
                  </Link>
                );
              })}
            </div>
          )}
        </div>
      )}

      {tab === "entities" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
          {investigations.length === 0 ? (
            <div className="case-card p-8 text-center text-sm text-[var(--mut)] md:col-span-2">
              No entity investigations archived yet.
            </div>
          ) : (
            investigations.map((inv) => (
              <Link
                key={inv.id}
                href={`/investigate?id=${inv.id}`}
                className="case-card p-4 flex items-center justify-between gap-3 hover:border-[var(--acc)] transition-colors min-w-0"
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-[var(--fg)]">{inv.entity_label}</span>
                    <StatusPill tone="info" className="case-mono">
                      {inv.entity_qid}
                    </StatusPill>
                  </div>
                  <div className="text-xs text-[var(--mut)] truncate">
                    {inv.final_verdict} · {inv.flagged_creators_count} flagged sources · {inv.entity_verified_items} items
                  </div>
                </div>
                <ExternalLink className="h-4 w-4 text-[var(--mut)] shrink-0" />
              </Link>
            ))
          )}
        </div>
      )}

      {tab === "cyber" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
          {hunts.length === 0 ? (
            <div className="case-card p-8 text-center text-sm text-[var(--mut)] md:col-span-2">
              No security IOC audits saved yet.
            </div>
          ) : (
            hunts.map((h) => (
              <Link
                key={h.id}
                href={`/hunt?id=${h.id}`}
                className="case-card p-4 flex items-center justify-between gap-3 hover:border-[var(--acc)] transition-colors min-w-0"
              >
                <div className="min-w-0 space-y-1">
                  <div className="text-sm font-semibold text-[var(--fg)] truncate">{h.target_input}</div>
                  <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--mut)]">
                    <StatusPill tone={h.risk_score >= 65 ? "danger" : h.risk_score >= 30 ? "warn" : "ok"} className="case-mono">
                      Risk {h.risk_score.toFixed(0)}/100
                    </StatusPill>
                    <span className="truncate">
                      {h.verdict_label} · {h.ioc_count} IOCs
                    </span>
                  </div>
                </div>
                <ExternalLink className="h-4 w-4 text-[var(--mut)] shrink-0" />
              </Link>
            ))
          )}
        </div>
      )}
    </div>
  );
}

export default function CaseLibraryPage() {
  return (
    <Suspense fallback={<div className="py-12 text-center text-sm text-[var(--mut)]">Loading Case Library</div>}>
      <CaseLibraryInner />
    </Suspense>
  );
}
