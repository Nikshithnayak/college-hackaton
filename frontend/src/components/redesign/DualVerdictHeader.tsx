"use client";

import { useState } from "react";
import { AlertCircle, CheckCircle2, HelpCircle, Info, ShieldAlert, Upload } from "lucide-react";
import { StatusPill, getScoreRate, toShortCaption, type SemanticTone } from "@/components/ui/WorkbenchPrimitives";
import type { AnalysisReport } from "@/lib/types";

function MetricWithTooltip({
  label,
  value,
  hint
}: {
  label: string;
  value: number;
  hint: string;
}) {
  const [showTip, setShowTip] = useState(false);
  const pct = Math.max(0, Math.min(100, Math.round(value)));

  return (
    <div className="relative space-y-1.5 min-w-0">
      <div className="flex items-center justify-between gap-2 text-xs">
        <button
          type="button"
          onClick={() => setShowTip((v) => !v)}
          onMouseEnter={() => setShowTip(true)}
          onMouseLeave={() => setShowTip(false)}
          onFocus={() => setShowTip(true)}
          onBlur={() => setShowTip(false)}
          className="cursor-help inline-flex items-center gap-1 text-[var(--mut)] hover:text-[var(--fg)] text-left min-w-0"
        >
          <span className="truncate">{label}</span>
          <Info className="h-3 w-3 shrink-0" aria-hidden="true" />
        </button>
        <span className="case-mono font-semibold tabular-nums text-[var(--fg)] shrink-0">{pct}%</span>
      </div>
      <div className="h-1.5 w-full rounded-full bg-[var(--bd)] overflow-hidden">
        <div className="h-full bg-[var(--ink)] transition-all duration-300" style={{ width: `${pct}%` }} />
      </div>
      {showTip && (
        <div
          role="tooltip"
          className="case-card absolute left-0 right-0 sm:right-auto sm:w-64 top-full mt-1.5 z-30 p-2.5 text-[11px] text-[var(--fg)] shadow-md leading-snug"
        >
          {hint}
        </div>
      )}
    </div>
  );
}

export function DualVerdictHeader({
  report,
  onAddClaimContext,
  onUploadOriginalClick
}: {
  report: AnalysisReport;
  onAddClaimContext?: () => void;
  onUploadOriginalClick?: () => void;
}) {
  const isDeepfakeOnly = report.analysis_mode === "deepfake";
  const mScore = report.verdict.media_authenticity_score;
  const cScore = report.verdict.claim_veracity_score;
  const hasClaim = Boolean(
    (report.input_caption && report.input_caption.trim()) ||
      report.claims.extracted_claims.length > 0 ||
      report.claims.ocr_text ||
      report.audio.transcript
  );

  const mediaAxis: {
    badge: "Likely Authentic" | "Manipulation Indicated" | "Synthetic / AI-Generated" | "Unverified";
    tone: SemanticTone;
    explanation: string;
  } =
    report.media_type === "text"
      ? {
          badge: "Unverified",
          tone: "neutral",
          explanation:
            report.analysis_mode === "misinformation"
              ? "Misinformation & evidence check ran on text/claim without a binary media attachment."
              : "Text-only claim submitted; no binary image, audio, or video asset supplied to inspect."
        }
      : report.provenance.ai_generated_asserted ||
        (report.visual.ml_fake_probability ?? 0) >= 0.72 ||
        (report.visual.gemini_visual_verdict === "fake" &&
          (report.visual.gemini_visual_probability ?? 0) >= 0.72 &&
          (report.visual.gemini_visual_category === "ai_generated" ||
            report.visual.gemini_visual_category === "deepfake_faceswap"))
      ? {
          badge: "Synthetic / AI-Generated",
          tone: "danger",
          explanation:
            report.visual.gemini_visual_summary ||
            "Model signatures, Gemini 2.5 visual forensics, or Content Credentials indicate synthetic visual or speech generation."
        }
      : mScore !== null && mScore !== undefined && mScore >= 56
      ? {
          badge: "Manipulation Indicated",
          tone: "danger",
          explanation:
            "Forensic compression, frequency, or biometric signals indicate the media was altered or spliced."
        }
      : mScore !== null && mScore !== undefined && mScore < 48
      ? {
          badge: "Likely Authentic",
          tone: "ok",
          explanation: report.provenance.c2pa_present
            ? "No visual or audio tampering detected, and origin Content Credentials are present."
            : "No visual or audio tampering detected, though platform re-encoding stripped camera credentials."
        }
      : {
          badge: "Unverified",
          tone: "warn",
          explanation:
            "Detector signals diverged or weakened below threshold due to heavy social re-compression."
        };

  const claimAxis: {
    badge: "Supported" | "Misleading / Out of Context" | "Contradicted" | "No Claim Provided";
    tone: SemanticTone;
    explanation: string;
  } = !hasClaim
    ? {
        badge: "No Claim Provided",
        tone: "neutral",
        explanation:
          report.analysis_mode === "deepfake"
            ? "Ran under the Multimodal Deepfake track; switch to Misinformation & Evidence if you also want to fact-check a caption."
            : "Media authenticity was inspected without an accompanying factual claim or caption."
      }
    : cScore !== null && cScore !== undefined && cScore >= 58
    ? {
        badge: report.claims.factcheck_verdict_summary?.toLowerCase().includes("false")
          ? "Contradicted"
          : "Misleading / Out of Context",
        tone: "danger",
        explanation:
          report.claims.cross_modal_mismatch ||
          report.claims.factcheck_verdict_summary ||
          "Claim conflicts with dated public records or visual landmarks."
      }
    : cScore !== null && cScore !== undefined && cScore <= 36 && report.claims.sources.length > 0
    ? {
        badge: "Supported",
        tone: "ok",
        explanation:
          report.claims.factcheck_verdict_summary ||
          `Corroborated across ${report.claims.sources.length} retrieved external reference(s).`
      }
    : report.verdict.verdict_label === "Out-of-Context / Cheapfake"
    ? {
        badge: "Misleading / Out of Context",
        tone: "warn",
        explanation:
          report.claims.cross_modal_mismatch ||
          "Authentic media is paired with conflicting caption context or outdated file dates."
      }
    : {
        badge: "No Claim Provided",
        tone: "neutral",
        explanation:
          report.claims.sources.length > 0
            ? `Found ${report.claims.sources.length} related web reference(s), though external consensus stays inconclusive.`
            : "No matching external fact-checks or contradicting archives found yet."
      };

  const aiReasons = Array.from(
    new Set(
      [
        ...(report.visual.gemini_visual_artifacts || []),
        ...(report.verdict.key_takeaways || []).map((k) => k.statement)
      ]
        .map((s) => toShortCaption(s, 92))
        .filter(Boolean)
    )
  ).slice(0, 3);

  const mediaRate = getScoreRate(mScore, "100");
  const claimRate = getScoreRate(cScore, "100");
  const deepfakeHeadline = toShortCaption(
    report.verdict.plain_english_summary || report.visual.gemini_visual_summary || mediaAxis.explanation,
    145
  );
  const misinfoHeadline = toShortCaption(
    hasClaim
      ? report.verdict.plain_english_summary || claimAxis.explanation
      : claimAxis.explanation,
    145
  );

  return (
    <div className="space-y-3 min-w-0">
      {isDeepfakeOnly ? (
        <div className="case-card p-4 space-y-3 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="case-mono text-[11px] uppercase tracking-wide text-[var(--mut)]">
                AI / Deepfake Score
              </span>
              {mediaRate.pct !== null && (
                <span className="case-mono text-2xl font-bold tabular-nums text-[var(--fg)] leading-none">
                  {mediaRate.pct}%
                </span>
              )}
              {mediaRate.pct !== null && (
                <StatusPill tone={mediaRate.tone} className="font-semibold">
                  {mediaRate.label}
                </StatusPill>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <StatusPill tone={mediaAxis.tone} className="text-xs px-2.5 py-1 font-semibold">
                {mediaAxis.tone === "ok" ? (
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                ) : mediaAxis.tone === "danger" ? (
                  <ShieldAlert className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                ) : (
                  <HelpCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                )}
                {mediaAxis.badge}
              </StatusPill>
              {report.visual.multimodal_branch_status && report.visual.multimodal_branch_status !== "UNANALYZED" && (
                <span className="case-mono text-[11px] px-2 py-0.5 rounded border border-[var(--bd)] bg-[var(--sub)] text-[var(--mut)]">
                  {report.visual.multimodal_branch_status}
                </span>
              )}
              {report.visual.gemini_visual_probability !== null && report.visual.gemini_visual_probability !== undefined && (
                <span className="case-mono text-[11px] px-2 py-0.5 rounded border border-[var(--bd)] bg-[var(--sub)] text-[var(--mut)]">
                  Gemini 2.5: {Math.round(report.visual.gemini_visual_probability * 100)}%
                </span>
              )}
            </div>
          </div>

          {mediaRate.pct !== null && (
            <div className="h-2 w-full rounded-full bg-[var(--bd)] overflow-hidden">
              <div
                className={`h-full ${mediaRate.barClass} transition-all duration-300`}
                style={{ width: `${Math.max(4, mediaRate.pct)}%` }}
              />
            </div>
          )}

          <p className="text-xs sm:text-sm font-medium text-[var(--fg)] m-0 leading-snug">
            {deepfakeHeadline}
          </p>

          {aiReasons.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-0.5">
              {aiReasons.map((reason, idx) => (
                <span
                  key={idx}
                  className="inline-flex items-center rounded-md border border-[var(--bd)] bg-[var(--sub)] px-2.5 py-1 text-[11px] text-[var(--mut)]"
                >
                  {reason}
                </span>
              ))}
            </div>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div className="case-card p-4 space-y-2.5 min-w-0">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-medium text-[var(--mut)]">Media Authenticity</span>
              {mediaRate.pct !== null ? (
                <div className="flex items-center gap-1.5">
                  <span className="case-mono text-base font-bold tabular-nums text-[var(--fg)]">
                    {mediaRate.pct}%
                  </span>
                  <StatusPill tone={mediaRate.tone}>{mediaRate.label}</StatusPill>
                </div>
              ) : (
                <StatusPill tone="neutral">TEXT ONLY</StatusPill>
              )}
            </div>
            {mediaRate.pct !== null && (
              <div className="h-1.5 w-full rounded-full bg-[var(--bd)] overflow-hidden">
                <div
                  className={`h-full ${mediaRate.barClass} transition-all duration-300`}
                  style={{ width: `${Math.max(4, mediaRate.pct)}%` }}
                />
              </div>
            )}
            <div className="flex flex-wrap items-center gap-2">
              <StatusPill tone={mediaAxis.tone} className="text-xs px-2 py-0.5 font-semibold">
                {mediaAxis.tone === "ok" ? (
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                ) : mediaAxis.tone === "danger" ? (
                  <ShieldAlert className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                ) : (
                  <HelpCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                )}
                {mediaAxis.badge}
              </StatusPill>
              {report.visual.gemini_visual_probability !== null && report.visual.gemini_visual_probability !== undefined && (
                <span className="case-mono text-[11px] px-2 py-0.5 rounded border border-[var(--bd)] bg-[var(--sub)] text-[var(--mut)]">
                  Gemini 2.5: {Math.round(report.visual.gemini_visual_probability * 100)}%
                </span>
              )}
            </div>
            <p className="text-xs text-[var(--mut)] m-0 leading-snug">
              {toShortCaption(mediaAxis.explanation, 115)}
            </p>
          </div>

          <div className="case-card p-4 space-y-2.5 min-w-0">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-medium text-[var(--mut)]">Misinformation Risk</span>
              {claimRate.pct !== null ? (
                <div className="flex items-center gap-1.5">
                  <span className="case-mono text-base font-bold tabular-nums text-[var(--fg)]">
                    {claimRate.pct}%
                  </span>
                  <StatusPill tone={claimRate.tone}>{claimRate.label}</StatusPill>
                </div>
              ) : (
                <StatusPill tone="neutral">{hasClaim ? "UNSCORED" : "NO CLAIM"}</StatusPill>
              )}
            </div>
            {claimRate.pct !== null && (
              <div className="h-1.5 w-full rounded-full bg-[var(--bd)] overflow-hidden">
                <div
                  className={`h-full ${claimRate.barClass} transition-all duration-300`}
                  style={{ width: `${Math.max(4, claimRate.pct)}%` }}
                />
              </div>
            )}
            <div>
              <StatusPill tone={claimAxis.tone} className="text-xs px-2 py-0.5 font-semibold">
                {claimAxis.tone === "ok" ? (
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                ) : claimAxis.tone === "danger" || claimAxis.tone === "warn" ? (
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                ) : (
                  <HelpCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                )}
                {claimAxis.badge}
              </StatusPill>
            </div>
            <p className="text-xs text-[var(--mut)] m-0 leading-snug">
              {misinfoHeadline}
            </p>
          </div>
        </div>
      )}

      <div className="case-card p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4 min-w-0">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 flex-1 min-w-0">
          <MetricWithTooltip
            label="Evidence sufficiency"
            value={report.verdict.evidence_sufficiency}
            hint="Measures how many independent modalities (visual, audio, provenance, web archives) provided verifiable evidence."
          />
          <MetricWithTooltip
            label="Signal agreement"
            value={report.verdict.signal_agreement}
            hint="Measures whether forensic detectors agree cleanly or contradict each other after compression."
          />
          <MetricWithTooltip
            label="Provenance integrity"
            value={report.verdict.provenance_integrity}
            hint="Measures whether C2PA capture credentials or original EXIF metadata stayed intact or were stripped."
          />
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0 pt-2 lg:pt-0 lg:border-l lg:border-[var(--bd)] lg:pl-4">
          {!isDeepfakeOnly && !hasClaim && onAddClaimContext && (
            <button
              type="button"
              onClick={onAddClaimContext}
              className="cursor-pointer rounded-md border border-[var(--acc)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--acc)] hover:bg-[var(--acc-soft)] transition-colors"
            >
              Add a claim to check context
            </button>
          )}
          {!report.provenance.c2pa_present && onUploadOriginalClick && (
            <button
              type="button"
              onClick={onUploadOriginalClick}
              className="cursor-pointer inline-flex items-center gap-1.5 rounded-md border border-[var(--bd)] bg-[var(--sub)] px-3 py-1.5 text-xs font-medium text-[var(--fg)] hover:border-[var(--bd-strong)] transition-colors"
            >
              <Upload className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              Compare uncompressed original
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
