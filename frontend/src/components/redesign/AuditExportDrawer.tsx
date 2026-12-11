"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  ExternalLink,
  FileJson,
  FileText,
  GitCompare,
  Lock,
  ShieldAlert,
  ShieldCheck
} from "lucide-react";
import { StatusPill } from "@/components/ui/WorkbenchPrimitives";
import { getApiBase, updateReportReview } from "@/lib/api";
import type { AnalysisReport } from "@/lib/types";

export function AuditExportDrawer({
  report,
  onReportUpdated
}: {
  report: AnalysisReport;
  onReportUpdated?: (updated: AnalysisReport) => void;
}) {
  const [analystStatus, setAnalystStatus] = useState<"needs_review" | "verified_by_analyst">(
    report.analyst_status || "needs_review"
  );
  const [analystNote, setAnalystNote] = useState(report.analyst_note || "");
  const [savingReview, setSavingReview] = useState(false);
  const [reviewFeedback, setReviewFeedback] = useState<string | null>(null);
  const [showRawReceipts, setShowRawReceipts] = useState(false);
  const [copiedLink, setCopiedLink] = useState(false);

  const apiBase = getApiBase();
  const resolveUrl = (raw?: string | null, fallback = "") =>
    raw ? raw.replace(/^https?:\/\/(localhost|127\.0\.0\.1):8000/, apiBase) : `${apiBase}${fallback}`;

  const proofCardUrl = resolveUrl(report.proof_card_url, `/api/reports/${report.id}/proof-card.png`);
  const dossierPdfUrl = resolveUrl(report.dossier_pdf_url, `/api/reports/${report.id}/dossier.pdf`);

  const cleanProcessingNotes = (report.processing_notes || []).filter(
    (n) => !/API_KEY|GEMINI_|API key not valid/i.test(n)
  );

  async function handleSaveReview(nextStatus: "needs_review" | "verified_by_analyst") {
    setAnalystStatus(nextStatus);
    setSavingReview(true);
    setReviewFeedback(null);
    try {
      const updated = await updateReportReview(report.id, {
        analyst_status: nextStatus,
        analyst_note: analystNote.trim() || null
      });
      onReportUpdated?.(updated);
      setReviewFeedback(
        nextStatus === "verified_by_analyst" ? "Signed off as verified by analyst." : "Marked as needing review."
      );
    } catch {
      setReviewFeedback("Unable to save sign-off to backend.");
    } finally {
      setSavingReview(false);
    }
  }

  function handleDownloadJson() {
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `casefile-${report.id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function handleCopyPermalink() {
    const target = `${window.location.origin}/report/${report.id}`;
    try {
      await navigator.clipboard.writeText(target);
      setCopiedLink(true);
      setTimeout(() => setCopiedLink(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  }

  return (
    <div className="space-y-4 min-w-0">
      <div className="case-card p-4 space-y-3 min-w-0">
        <h3 className="text-sm font-semibold text-[var(--fg)] m-0">Chain of Custody &amp; Provenance Pipeline</h3>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {report.verdict.provenance_chain.map((step, i) => {
            const cls =
              step.status === "ok"
                ? "border-[var(--grn)]/40 text-[var(--grn)] bg-[var(--grn-soft)]"
                : step.status === "bad"
                ? "border-[var(--red)]/40 text-[var(--red)] bg-[var(--red-soft)]"
                : "border-[var(--bd)] text-[var(--mut)] bg-[var(--sub)]";
            return (
              <div key={step.stage} className="flex items-center gap-2">
                <div className={`rounded-lg border px-3 py-2 ${cls}`}>
                  <div className="text-[11px] font-medium opacity-80">{step.stage}</div>
                  <div className="font-semibold">{step.detail}</div>
                </div>
                {i < report.verdict.provenance_chain.length - 1 && (
                  <ArrowRight className="h-3.5 w-3.5 text-[var(--mut)] shrink-0" aria-hidden="true" />
                )}
              </div>
            );
          })}
        </div>
        <p className="text-xs text-[var(--mut)] m-0">{report.verdict.provenance_note}</p>

        {report.redirect_hops && report.redirect_hops.length > 1 && (
          <div className="pt-2 border-t border-[var(--bd)] space-y-1 min-w-0">
            <div className="text-xs font-medium text-[var(--mut)]">
              URL Redirect Trail ({report.redirect_hops.length} hops)
            </div>
            <div className="case-mono text-[11px] text-[var(--fg)] space-y-0.5 break-all">
              {report.redirect_hops.map((h, i) => (
                <div key={i}>
                  {i + 1}. [{h.status_code}] {h.domain}: <span className="text-[var(--mut)]">{h.url}</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 min-w-0">
        <div className="case-card p-4 space-y-3 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-[var(--fg)] m-0">Human Analyst Sign-Off</h3>
            <StatusPill tone={analystStatus === "verified_by_analyst" ? "ok" : "warn"}>
              {analystStatus === "verified_by_analyst" ? "Verified by Analyst" : "Needs Review"}
            </StatusPill>
          </div>

          <textarea
            id="analyst-review-note"
            name="analystReviewNote"
            rows={2}
            value={analystNote}
            onChange={(e) => setAnalystNote(e.target.value)}
            placeholder="Optional reviewer note persisted with this case file"
            aria-label="Analyst review note"
            className="w-full rounded-lg border border-[var(--bd)] bg-[var(--sub)] px-3 py-2 text-xs text-[var(--fg)] focus:border-[var(--acc)] focus:outline-none"
          />

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={savingReview}
              onClick={() => handleSaveReview("verified_by_analyst")}
              className={`cursor-pointer inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium transition-colors ${
                analystStatus === "verified_by_analyst"
                  ? "bg-[var(--grn)] text-white border-[var(--grn)]"
                  : "border-[var(--bd)] bg-[var(--card)] text-[var(--fg)] hover:border-[var(--grn)]"
              }`}
            >
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Mark Verified
            </button>
            <button
              type="button"
              disabled={savingReview}
              onClick={() => handleSaveReview("needs_review")}
              className="cursor-pointer rounded-md border border-[var(--bd)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--mut)] hover:text-[var(--fg)]"
            >
              Flag Needs Review
            </button>
            {reviewFeedback && <span className="text-xs text-[var(--grn)]">{reviewFeedback}</span>}
          </div>
        </div>

        <div className="case-card p-4 space-y-3 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-[var(--fg)] m-0">Cryptographic Ledger &amp; Exports</h3>
            {report.ledger_proof && (
              <StatusPill tone="ok" className="case-mono">
                <Lock className="h-3 w-3" aria-hidden="true" />
                Ledger #{report.ledger_proof.seq}
              </StatusPill>
            )}
          </div>

          <div className="case-mono text-[11px] text-[var(--mut)] bg-[var(--sub)] border border-[var(--bd)] rounded-lg p-2.5 space-y-1 break-all">
            <div>File SHA-256: {report.sha256_hash}</div>
            {report.ledger_proof && <div>Chain Hash: {report.ledger_proof.entry_hash}</div>}
          </div>

          <div className="flex flex-wrap gap-2">
            <a
              href={dossierPdfUrl}
              download={`casefile-${report.id}.pdf`}
              className="inline-flex items-center gap-1.5 rounded-md bg-[var(--ink)] px-3 py-1.5 text-xs font-medium text-[var(--bg)] hover:opacity-90"
            >
              <FileText className="h-3.5 w-3.5" aria-hidden="true" />
              PDF Dossier
            </a>
            <a
              href={proofCardUrl}
              download={`casefile-proof-${report.id}.png`}
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--bd)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--fg)] hover:border-[var(--bd-strong)]"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              Proof Card PNG
            </a>
            <button
              type="button"
              onClick={handleDownloadJson}
              className="cursor-pointer inline-flex items-center gap-1.5 rounded-md border border-[var(--bd)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--fg)] hover:border-[var(--bd-strong)]"
            >
              <FileJson className="h-3.5 w-3.5" aria-hidden="true" />
              JSON
            </button>
            <button
              type="button"
              onClick={handleCopyPermalink}
              className="cursor-pointer inline-flex items-center gap-1.5 rounded-md border border-[var(--bd)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--fg)] hover:border-[var(--bd-strong)]"
            >
              {copiedLink ? <Check className="h-3.5 w-3.5 text-[var(--grn)]" /> : <Copy className="h-3.5 w-3.5" />}
              {copiedLink ? "Copied" : "Copy link"}
            </button>
            {report.media_type === "image" && (
              <Link
                href={`/compare?case=${report.id}`}
                className="inline-flex items-center gap-1.5 rounded-md border border-[var(--bd)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--fg)] hover:border-[var(--acc)]"
              >
                <GitCompare className="h-3.5 w-3.5" aria-hidden="true" />
                Compare Copy
              </Link>
            )}
            {(report.input_url || report.claims.ocr_text) && (
              <Link
                href={`/hunt?q=${encodeURIComponent(report.input_url || report.claims.ocr_text || "")}`}
                className="inline-flex items-center gap-1.5 rounded-md border border-[var(--bd)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--fg)] hover:border-[var(--acc)]"
              >
                <ShieldAlert className="h-3.5 w-3.5 text-[var(--acc)]" aria-hidden="true" />
                Inspect IOCs
              </Link>
            )}
          </div>
        </div>
      </div>

      <div className="case-card p-4 min-w-0">
        <button
          type="button"
          onClick={() => setShowRawReceipts((v) => !v)}
          aria-expanded={showRawReceipts}
          className="w-full cursor-pointer flex items-center justify-between text-xs font-semibold text-[var(--fg)]"
        >
          <span className="inline-flex items-center gap-1.5">
            <CheckCircle2 className="h-3.5 w-3.5 text-[var(--acc)]" aria-hidden="true" />
            Computed Forensic Receipts &amp; Telemetry ({report.receipts.length})
          </span>
          {showRawReceipts ? <ChevronUp className="h-4 w-4 text-[var(--mut)]" /> : <ChevronDown className="h-4 w-4 text-[var(--mut)]" />}
        </button>

        {showRawReceipts && (
          <div className="mt-3 pt-3 border-t border-[var(--bd)] space-y-3">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              {report.receipts.map((r) => (
                <div key={r.id} className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-3 text-xs space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-[var(--fg)]">
                      <span className="case-mono text-[var(--acc)] mr-1.5">[{r.id}]</span>
                      {r.title}
                    </span>
                    {r.metric_value && <span className="case-mono text-[11px] text-[var(--mut)]">{r.metric_value}</span>}
                  </div>
                  <p className="m-0 text-[var(--mut)] leading-snug break-words">{r.explanation}</p>
                  {r.source_url && (
                    <a
                      href={r.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-[var(--acc)] hover:underline"
                    >
                      Source <ExternalLink className="h-3 w-3" />
                    </a>
                  )}
                </div>
              ))}
            </div>

            {cleanProcessingNotes.length > 0 && (
              <div className="text-xs text-[var(--mut)] space-y-1 pt-2 border-t border-[var(--bd)]">
                <div className="font-medium text-[var(--fg)]">Pipeline Acquisition Notes</div>
                {cleanProcessingNotes.map((n, i) => (
                  <div key={i}>· {n}</div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
