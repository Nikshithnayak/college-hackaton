"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ChevronDown,
  ChevronUp,
  Download,
  ExternalLink,
  FileText,
  ScanSearch
} from "lucide-react";
import { SegmentedTabs, StatusPill, getScoreRate, parseSubmittedContext, toShortCaption } from "@/components/ui/WorkbenchPrimitives";
import { getApiBase } from "@/lib/api";
import type { AnalysisReport } from "@/lib/types";
import { AuditExportDrawer } from "./AuditExportDrawer";
import { DualVerdictHeader } from "./DualVerdictHeader";
import { EvidenceTimeline } from "./EvidenceTimeline";
import { ForensicCompareSlider } from "./ForensicCompareSlider";

type ReportTab = "overview" | "forensics" | "sources" | "audit";

function parseReceiptScore(receipt: AnalysisReport["receipts"][number]): number | null {
  const pctMatch = receipt.metric_value?.match(/(\d+(?:\.\d+)?)\s*%/);
  if (pctMatch) return Number(pctMatch[1]);
  const rawNumMatch = receipt.metric_value?.match(/^(\d+(?:\.\d+)?)\s*\/\s*100/);
  if (rawNumMatch) return Number(rawNumMatch[1]);
  if (receipt.id === "R-C2PA" && receipt.severity === "critical") return 95;
  return null;
}

export function TabbedCasefileReport({
  report,
  onReportUpdated,
  onAddClaimContext,
  onUploadOriginalClick
}: {
  report: AnalysisReport;
  onReportUpdated?: (updated: AnalysisReport) => void;
  onAddClaimContext?: () => void;
  onUploadOriginalClick?: () => void;
}) {
  const [activeTab, setActiveTab] = useState<ReportTab>("overview");
  const [showTranscript, setShowTranscript] = useState(false);

  const apiBase = getApiBase();
  const resolveApiUrl = (rawUrl?: string | null) =>
    rawUrl ? rawUrl.replace(/^https?:\/\/(localhost|127\.0\.0\.1):8000/, apiBase) : null;

  const previewUrl = resolveApiUrl(report.visual.original_preview_url);
  const sourceMediaUrl = resolveApiUrl(report.source_media_url);
  const dossierPdfUrl = resolveApiUrl(report.dossier_pdf_url) || `${apiBase}/api/reports/${report.id}/dossier.pdf`;
  const mediaSignalCount = report.verdict.signal_matrix.length + report.visual.frame_timeline.length;

  const parsedContext = parseSubmittedContext(report.input_caption);
  const isDeepfakeOnly = report.analysis_mode === "deepfake";
  const effectiveTab: ReportTab = isDeepfakeOnly && activeTab === "sources" ? "overview" : activeTab;

  const tabs: Array<{ id: ReportTab; label: string; count: number }> = isDeepfakeOnly
    ? [
        { id: "overview", label: "Why It Is AI / Deepfake", count: report.receipts.length },
        { id: "forensics", label: "Deepfake Forensics & Visuals", count: mediaSignalCount },
        { id: "audit", label: "Provenance & Export", count: report.receipts.length }
      ]
    : [
        { id: "overview", label: "Overview & Evidence", count: report.receipts.length },
        { id: "forensics", label: "Media Forensics & Visuals", count: mediaSignalCount },
        { id: "sources", label: "Sources, Timeline & Spread", count: report.claims.sources.length },
        { id: "audit", label: "Audit Trail & Export", count: report.receipts.length }
      ];

  const isVerified = report.analyst_status === "verified_by_analyst";

  return (
    <div className="space-y-4 min-w-0">
      {/* Compact Dossier Control Header */}
      <div className="case-card px-4 py-3 flex flex-wrap items-center justify-between gap-3 min-w-0">
        <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--mut)] min-w-0">
          <span className="case-mono font-semibold text-[var(--fg)]">Case #{report.id}</span>
          <span>·</span>
          <span className="truncate">{report.media_meta_summary || report.media_type}</span>
          <span>·</span>
          <span className="case-mono">{new Date(report.created_at).toLocaleDateString()}</span>
          {report.analysis_mode && report.analysis_mode !== "auto" && (
            <StatusPill tone="neutral" className="case-mono">
              {report.analysis_mode === "deepfake" ? "Multimodal Deepfake" : "Misinformation & Evidence"}
            </StatusPill>
          )}
          {report.scraping_method && (
            <StatusPill tone="info" className="case-mono">
              {report.scraping_method}
            </StatusPill>
          )}
          <StatusPill tone={isVerified ? "ok" : "warn"}>
            {isVerified ? "Verified by Analyst" : "Needs Review"}
          </StatusPill>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs shrink-0">
          <a
            href={dossierPdfUrl}
            download={`casefile-${report.id}.pdf`}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--bd)] bg-[var(--sub)] px-2.5 py-1 font-medium text-[var(--fg)] hover:border-[var(--bd-strong)] transition-colors"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            PDF Dossier
          </a>
          <Link
            href={`/report/${report.id}`}
            className="inline-flex items-center gap-1 rounded-md border border-[var(--bd)] bg-[var(--card)] px-2.5 py-1 font-medium text-[var(--acc)] hover:border-[var(--acc)] transition-colors"
          >
            Permalink <ExternalLink className="h-3 w-3" aria-hidden="true" />
          </Link>
        </div>
      </div>

      {/* Near-Duplicate Alert Banner */}
      {report.near_duplicates && report.near_duplicates.length > 0 && (
        <div className="case-card border-l-4 border-l-[var(--amb)] p-3.5 flex flex-wrap items-center justify-between gap-3 min-w-0">
          <div className="flex items-start gap-2.5 min-w-0">
            <ScanSearch className="h-4 w-4 text-[var(--amb)] shrink-0 mt-0.5" aria-hidden="true" />
            <div className="text-xs min-w-0">
              <div className="font-semibold text-[var(--amb)]">
                Perceptual Match Found ({report.near_duplicates.length})
              </div>
              <p className="m-0 mt-0.5 text-[var(--mut)] break-words">
                Matches previously audited Case{" "}
                <strong className="case-mono text-[var(--fg)]">#{report.near_duplicates[0].report_id}</strong> (hamming
                distance {report.near_duplicates[0].hamming_distance}/64, prior verdict{" "}
                <strong>{report.near_duplicates[0].verdict_stamp}</strong>).
              </p>
            </div>
          </div>
          <Link
            href={`/report/${report.near_duplicates[0].report_id}`}
            className="text-xs font-medium text-[var(--acc)] hover:underline shrink-0"
          >
            View matched case →
          </Link>
        </div>
      )}

      {/* Dual-Axis Assessment Header */}
      <DualVerdictHeader
        report={report}
        onAddClaimContext={onAddClaimContext}
        onUploadOriginalClick={onUploadOriginalClick}
      />

      {/* Workspace Navigation */}
      <SegmentedTabs
        tabs={tabs}
        activeTab={effectiveTab}
        onChange={setActiveTab}
        ariaLabel="Investigation report sections"
      />

      {/* Tab 1: Overview */}
      {effectiveTab === "overview" && (
        <div className="grid grid-cols-1 lg:grid-cols-[0.95fr_1.35fr] gap-4 items-start min-w-0">
          <div className="space-y-3.5 min-w-0">
            <div className="case-card p-4 space-y-3 min-w-0">
              <div className="flex items-center justify-between gap-2 text-xs font-medium text-[var(--mut)]">
                <span>{isDeepfakeOnly ? "Inspected Media" : "Submitted Evidence"}</span>
                <span className="case-mono uppercase text-[11px]">{report.media_type}</span>
              </div>

              {report.media_type === "video" && sourceMediaUrl ? (
                <video
                  src={sourceMediaUrl}
                  controls
                  preload="metadata"
                  poster={previewUrl || undefined}
                  className="w-full max-h-[260px] rounded-lg bg-black border border-[var(--bd)]"
                />
              ) : report.media_type === "audio" && sourceMediaUrl ? (
                <audio src={sourceMediaUrl} controls preload="metadata" className="w-full" />
              ) : previewUrl ? (
                <img
                  src={previewUrl}
                  alt="Submitted media preview"
                  className="w-full aspect-[16/10] rounded-lg border border-[var(--bd)] object-cover"
                />
              ) : (
                <div className="rounded-md border border-[var(--bd)] bg-[var(--sub)]/60 px-3 py-2.5 flex items-center gap-2 text-xs text-[var(--mut)]">
                  <FileText className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span className="truncate">{report.media_meta_summary || `${report.media_type} submission`}</span>
                </div>
              )}

              {isDeepfakeOnly ? (
                <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--mut)]">
                  {report.visual.gemini_visual_category && (
                    <span className="case-mono rounded border border-[var(--bd)] bg-[var(--sub)] px-2 py-0.5">
                      Category: {report.visual.gemini_visual_category.replaceAll("_", " ")}
                    </span>
                  )}
                  {report.visual.model_used && (
                    <span className="case-mono rounded border border-[var(--bd)] bg-[var(--sub)] px-2 py-0.5 truncate max-w-full">
                      Detector: {report.visual.model_used}
                    </span>
                  )}
                </div>
              ) : parsedContext.primaryClaim ? (
                <div className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-3 space-y-1.5 min-w-0 overflow-hidden">
                  <div className="text-[11px] font-medium text-[var(--mut)]">Submitted Claim / Title</div>
                  <p className="m-0 text-sm text-[var(--fg)] leading-relaxed break-words">
                    {parsedContext.primaryClaim}
                  </p>
                  {parsedContext.platformNote && (
                    <p className="case-mono m-0 text-[11px] text-[var(--mut)] break-words">
                      {parsedContext.platformNote}
                    </p>
                  )}
                </div>
              ) : (
                <p className="text-xs text-[var(--mut)] m-0">
                  No accompanying claim provided; assessed on media signals and provenance only.
                </p>
              )}

              {report.input_url && (
                <div className="case-mono text-[11px] text-[var(--mut)] break-all">
                  Source URL: {report.input_url}
                </div>
              )}
            </div>

            {!isDeepfakeOnly && (report.audio.transcript || report.claims.ocr_text || parsedContext.extractedTranscriptSnippet) && (
              <div className="case-card p-4 space-y-2 min-w-0">
                <button
                  type="button"
                  onClick={() => setShowTranscript((v) => !v)}
                  aria-expanded={showTranscript}
                  className="w-full cursor-pointer flex items-center justify-between text-xs font-semibold text-[var(--fg)]"
                >
                  <span className="inline-flex items-center gap-1.5">
                    <FileText className="h-3.5 w-3.5 text-[var(--acc)] shrink-0" aria-hidden="true" />
                    Speech Transcript &amp; On-Screen Text
                  </span>
                  {showTranscript ? (
                    <ChevronUp className="h-4 w-4 text-[var(--mut)] shrink-0" />
                  ) : (
                    <ChevronDown className="h-4 w-4 text-[var(--mut)] shrink-0" />
                  )}
                </button>

                {showTranscript && (
                  <div className="pt-2 border-t border-[var(--bd)] space-y-2.5 text-xs">
                    {(report.audio.transcript || parsedContext.extractedTranscriptSnippet) && (
                      <div className="space-y-1">
                        <div className="font-medium text-[var(--mut)]">Transcript</div>
                        <p className="m-0 text-[var(--fg)] leading-relaxed whitespace-pre-wrap break-words">
                          {report.audio.transcript || parsedContext.extractedTranscriptSnippet}
                        </p>
                      </div>
                    )}
                    {report.claims.ocr_text && (
                      <div className="space-y-1">
                        <div className="font-medium text-[var(--mut)]">On-Screen Text (OCR)</div>
                        <p className="case-mono m-0 text-[11px] text-[var(--fg)] leading-relaxed break-words">
                          {report.claims.ocr_text}
                        </p>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="case-card p-4 space-y-3 min-w-0">
            <div className="flex items-center justify-between gap-2">
              <h3 className="m-0 text-sm font-semibold text-[var(--fg)]">
                {isDeepfakeOnly ? "Detection Scores & Short Reasons" : "Evidence Breakdown"}
              </h3>
              <span className="case-mono text-[11px] text-[var(--mut)]">
                {report.receipts.length} {isDeepfakeOnly ? "checks" : "sources & signals"}
              </span>
            </div>

            {isDeepfakeOnly && report.visual.gemini_visual_artifacts && report.visual.gemini_visual_artifacts.length > 0 && (
              <div className="rounded-lg border border-[var(--bd)] bg-[var(--sub)]/70 p-3 space-y-1.5">
                <div className="text-[11px] font-semibold uppercase tracking-wide text-[var(--mut)]">
                  Key AI Visual Cues
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {report.visual.gemini_visual_artifacts.map((cue, idx) => (
                    <span
                      key={idx}
                      className="rounded-md border border-[var(--bd)] bg-[var(--card)] px-2.5 py-1 text-xs text-[var(--fg)]"
                    >
                      {toShortCaption(cue, 78)}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {report.receipts.length === 0 ? (
              <p className="m-0 text-xs text-[var(--mut)]">
                {isDeepfakeOnly
                  ? "No deepfake signal telemetry recorded."
                  : "No forensic receipt was generated. The submission is not evidence-complete."}
              </p>
            ) : (
              <div className="space-y-2">
                {[...report.receipts]
                  .sort((a, b) => {
                    const sevWeight = { critical: 3, warning: 2, info: 1 } as const;
                    const sDiff = (sevWeight[b.severity] || 0) - (sevWeight[a.severity] || 0);
                    if (sDiff !== 0) return sDiff;
                    return (parseReceiptScore(b) ?? -1) - (parseReceiptScore(a) ?? -1);
                  })
                  .slice(0, 10)
                  .map((receipt) => {
                  const parsedNum = parseReceiptScore(receipt);
                  const rate = getScoreRate(parsedNum, "100");
                  const rateTone =
                    parsedNum !== null
                      ? rate.tone
                      : receipt.severity === "critical"
                      ? "danger"
                      : receipt.severity === "warning"
                      ? "warn"
                      : "neutral";
                  const badgeLabel =
                    parsedNum !== null
                      ? `${rate.pct}% · ${rate.label}`
                      : receipt.metric_value || (receipt.severity === "critical" ? "FLAGGED" : receipt.severity.toUpperCase());

                  return (
                    <div key={receipt.id} className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-3 space-y-1.5 min-w-0">
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0 flex-1">
                          <span className="text-xs font-semibold text-[var(--fg)] truncate">{receipt.title}</span>
                          <span className="case-mono text-[10px] text-[var(--mut)] shrink-0">{receipt.id}</span>
                        </div>
                        <StatusPill tone={rateTone} className="case-mono shrink-0">
                          {badgeLabel}
                        </StatusPill>
                      </div>

                      {parsedNum !== null && (
                        <div className="h-1 w-full rounded-full bg-[var(--bd)] overflow-hidden">
                          <div
                            className={`h-full ${rate.barClass} transition-all duration-300`}
                            style={{ width: `${Math.max(4, rate.pct ?? 0)}%` }}
                          />
                        </div>
                      )}

                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="m-0 text-xs text-[var(--mut)] leading-snug flex-1 min-w-[180px]">
                          {toShortCaption(receipt.explanation, 118)}
                        </p>
                        {!isDeepfakeOnly && receipt.source_url && (
                          <a
                            href={receipt.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--acc)] hover:underline shrink-0"
                          >
                            Source
                            <ExternalLink className="h-3 w-3 shrink-0" aria-hidden="true" />
                          </a>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {effectiveTab === "forensics" && <ForensicCompareSlider report={report} />}

      {!isDeepfakeOnly && effectiveTab === "sources" && <EvidenceTimeline report={report} />}

      {effectiveTab === "audit" && <AuditExportDrawer report={report} onReportUpdated={onReportUpdated} />}
    </div>
  );
}
