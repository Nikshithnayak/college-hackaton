"use client";

import { useState } from "react";
import { Bot, ChevronDown, ChevronUp, ExternalLink } from "lucide-react";
import { StatusPill, type SemanticTone } from "@/components/ui/WorkbenchPrimitives";
import type { AgentAnalysisCard, AnalysisReport } from "@/lib/types";

interface ConsensusAgentRow {
  id: string;
  name: string;
  role: string;
  stance: string;
  tone: SemanticTone;
  confidence: number;
  takeaway: string;
  reasoning: string;
  citations: string[];
}

function deriveSixPillarAgents(report: AnalysisReport): ConsensusAgentRow[] {
  const visScore = report.visual.ml_fake_probability;
  const audScore = report.audio.peak_chunk_probability ?? report.audio.ml_spoof_probability;
  const c2paStatus = report.provenance.c2pa_status;
  const claimScore = report.verdict.claim_veracity_score;
  const dateFlag = report.receipts.find((r) => r.id === "R-DATE");
  const webReceipts = report.receipts.filter((r) => r.id.startsWith("R-WEB") || r.id === "R-FACTCHECK");

  const visRow: ConsensusAgentRow = !report.visual.analyzed
    ? {
        id: "visual",
        name: "Visual Forensics Analyst",
        role: "Frame & Pixel Inspector",
        stance: "Not Applicable",
        tone: "neutral",
        confidence: 50,
        takeaway: "No visual stream analyzed for this submission.",
        reasoning: "Text or audio-only input bypassed visual ELA, FFT, and vision model scanning.",
        citations: []
      }
    : {
        id: "visual",
        name: "Visual Forensics Analyst",
        role: "Frame & Pixel Inspector",
        stance: (visScore ?? 0) >= 0.62 ? "Synthetic Signals" : (visScore ?? 0) <= 0.38 ? "Clean Frames" : "Mixed Signals",
        tone: (visScore ?? 0) >= 0.62 ? "danger" : (visScore ?? 0) <= 0.38 ? "ok" : "warn",
        confidence: Math.round(50 + Math.abs(((visScore ?? 0.5) - 0.5) * 90)),
        takeaway: `Vision classifier scored manipulation at ${((visScore ?? 0) * 100).toFixed(0)}%, ELA ${report.visual.ela_anomaly_score?.toFixed(0) ?? "N/A"}/100.`,
        reasoning:
          report.receipts.find((r) => r.id === "R-VIS")?.explanation ||
          "Inspected visual gradients, JPEG error level consistency, and frequency traces.",
        citations: report.receipts.filter((r) => r.modality === "visual").map((r) => `[${r.id}] ${r.title}`)
      };

  const audRow: ConsensusAgentRow = !report.audio.analyzed || !report.audio.has_audio_stream
    ? {
        id: "audio",
        name: "Audio & Voice Auditor",
        role: "Speech & Clone Detector",
        stance: "No Audio",
        tone: "neutral",
        confidence: 50,
        takeaway: "No spoken audio track present for voice-clone scanning.",
        reasoning: "Submission lacked a spoken audio stream for windowed voice-clone inspection.",
        citations: []
      }
    : {
        id: "audio",
        name: "Audio & Voice Auditor",
        role: "Speech & Clone Detector",
        stance: (audScore ?? 0) >= 0.62 ? "Voice Spoof Risk" : (audScore ?? 0) <= 0.38 ? "Natural Speech" : "Uncertain Audio",
        tone: (audScore ?? 0) >= 0.62 ? "danger" : (audScore ?? 0) <= 0.38 ? "ok" : "warn",
        confidence: Math.round(50 + Math.abs(((audScore ?? 0.5) - 0.5) * 90)),
        takeaway: `Scanned ${report.audio.chunk_timeline.length} window(s); peak spoof score ${((audScore ?? 0) * 100).toFixed(0)}%.`,
        reasoning:
          report.receipts.find((r) => r.id === "R-AUD")?.explanation ||
          "Evaluated spectral speech windows for vocoder and neural synthesis signatures.",
        citations: report.receipts.filter((r) => r.modality === "audio").map((r) => `[${r.id}] ${r.metric_value || r.title}`)
      };

  const provRow: ConsensusAgentRow = {
    id: "provenance",
    name: "Provenance Inspector",
    role: "C2PA & Metadata Auditor",
    stance:
      c2paStatus === "valid_camera"
        ? "Signed Origin"
        : c2paStatus === "ai_asserted"
        ? "AI Tagged"
        : "Credentials Stripped",
    tone: c2paStatus === "valid_camera" ? "ok" : c2paStatus === "ai_asserted" ? "danger" : "warn",
    confidence: Math.max(15, Math.round(report.verdict.provenance_integrity)),
    takeaway:
      report.verdict.provenance_note ||
      (c2paStatus === "valid_camera"
        ? "Valid camera capture signature preserved."
        : "Platform upload stripped C2PA credentials; missing provenance alone does not prove manipulation."),
    reasoning:
      report.receipts.find((r) => r.id === "R-C2PA")?.explanation ||
      "Inspected cryptographic Content Credentials, EXIF tags, and container encoder metadata.",
    citations: report.receipts.filter((r) => r.modality === "provenance").map((r) => `[${r.id}] ${r.title}`)
  };

  const crossModalRisk = report.claims.cross_modal_risk_score ?? 0;
  const isContextFlagged = crossModalRisk >= 55 || Boolean(dateFlag);
  const contextConfidence = isContextFlagged
    ? Math.max(55, Math.round(crossModalRisk))
    : report.claims.ocr_text || report.input_caption || report.audio.transcript
    ? Math.max(60, Math.round(100 - crossModalRisk))
    : 50;

  const contextRow: ConsensusAgentRow = {
    id: "context",
    name: "Temporal & Context Checker",
    role: "Cross-Modal & Date Match",
    stance: isContextFlagged
      ? "Context Mismatch"
      : report.claims.ocr_text || report.input_caption || report.audio.transcript
      ? "Consistent"
      : "No Context",
    tone: isContextFlagged
      ? "warn"
      : report.claims.ocr_text || report.input_caption || report.audio.transcript
      ? "ok"
      : "neutral",
    confidence: contextConfidence,
    takeaway:
      report.claims.cross_modal_mismatch ||
      dateFlag?.explanation ||
      "No temporal or cross-modal contradiction flagged against file creation metadata.",
    reasoning:
      report.claims.cross_modal_mismatch ||
      "Compared embedded OCR banners, speech transcripts, and creation timestamps against accompanying context.",
    citations: report.receipts.filter((r) => r.modality === "cross_modal").map((r) => `[${r.id}] ${r.title}`)
  };

  const webRow: ConsensusAgentRow = {
    id: "web",
    name: "Fact-Check & Web Investigator",
    role: "Archives & External Sources",
    stance:
      (claimScore ?? 0) >= 58
        ? "Refuted Externally"
        : report.claims.sources.length > 0 && (claimScore ?? 50) <= 36
        ? "Corroborated"
        : report.claims.sources.length > 0
        ? "Mixed Coverage"
        : "No Match Found",
    tone:
      (claimScore ?? 0) >= 58
        ? "danger"
        : report.claims.sources.length > 0 && (claimScore ?? 50) <= 36
        ? "ok"
        : "warn",
    confidence: Math.round(claimScore !== null && claimScore !== undefined ? 50 + Math.abs(claimScore - 50) * 0.85 : 52),
    takeaway:
      report.claims.factcheck_verdict_summary ||
      `Matched ${report.claims.sources.length} external news, fact-check, Wikipedia, or archive record(s).`,
    reasoning:
      report.claims.factcheck_verdict_summary ||
      "Queried Google Fact Check, GDELT, Google News, Wikipedia, Wikimedia Commons, Wayback Machine, and Fact-Check Radar.",
    citations: [
      ...webReceipts.map((r) => r.source_url || r.title),
      ...report.claims.sources.slice(0, 3).map((s) => `${s.publisher || s.source_kind}: ${s.url}`)
    ]
  };

  const arbiterRow: ConsensusAgentRow = {
    id: "arbiter",
    name: "Chief Casefile Arbiter",
    role: "Calibrated Two-Axis Verdict",
    stance: report.verdict.verdict_label,
    tone: report.verdict.stamp_tone === "grn" ? "ok" : report.verdict.stamp_tone === "red" ? "danger" : "warn",
    confidence: Math.round(report.verdict.confidence),
    takeaway: report.verdict.plain_english_summary,
    reasoning:
      report.verdict.counterfactuals.join(" ") ||
      "Synthesized independent media and claim axes without forcing uncalibrated binary certainty.",
    citations: report.verdict.key_takeaways.slice(0, 3).map((k) => `${k.receipt_ids.join(",")}: ${k.statement}`)
  };

  return [visRow, audRow, provRow, contextRow, webRow, arbiterRow];
}

export function AgentConsensusGrid({
  report,
  customAgents
}: {
  report?: AnalysisReport;
  customAgents?: AgentAnalysisCard[];
}) {
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const agents: ConsensusAgentRow[] = customAgents
    ? customAgents.map((a) => ({
        id: a.agent_id,
        name: a.agent_name,
        role: a.role,
        stance: a.stance,
        tone:
          a.stance.toLowerCase().includes("high") ||
          a.stance.toLowerCase().includes("deepfake") ||
          a.stance.toLowerCase().includes("malicious")
            ? "danger"
            : a.stance.toLowerCase().includes("authentic") || a.stance.toLowerCase().includes("clean")
            ? "ok"
            : "warn",
        confidence: Math.round(a.confidence),
        takeaway: a.key_finding.replace(/\*([^*]+)\*/g, "$1"),
        reasoning: a.key_finding.replace(/\*([^*]+)\*/g, "$1"),
        citations: a.evidence_cited
      }))
    : report
    ? deriveSixPillarAgents(report)
    : [];

  return (
    <div className="space-y-3 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-[var(--fg)] flex items-center gap-2 m-0">
          <Bot className="h-4 w-4 text-[var(--acc)] shrink-0" aria-hidden="true" />
          6-Agent Consensus Summary
        </h3>
        <span className="text-xs text-[var(--mut)]">Expand any row for citations</span>
      </div>

      <div className="space-y-2">
        {agents.map((ag) => {
          const isOpen = expandedId === ag.id;
          return (
            <div key={ag.id} className="rounded-lg border border-[var(--bd)] bg-[var(--card)] overflow-hidden min-w-0">
              <button
                type="button"
                aria-expanded={isOpen}
                onClick={() => setExpandedId(isOpen ? null : ag.id)}
                className="w-full cursor-pointer p-3 text-left flex items-center justify-between gap-2.5 hover:bg-[var(--sub)]/70 transition-colors min-w-0"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-semibold text-[var(--fg)]">{ag.name}</span>
                    <StatusPill tone={ag.tone}>{ag.stance}</StatusPill>
                    <span className="case-mono text-[11px] tabular-nums text-[var(--mut)]">{ag.confidence}%</span>
                  </div>
                  <p className="text-xs text-[var(--mut)] m-0 line-clamp-2 leading-snug">{ag.takeaway}</p>
                </div>
                <span className="text-[var(--mut)] shrink-0">
                  {isOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                </span>
              </button>

              {isOpen && (
                <div className="border-t border-[var(--bd)] bg-[var(--sub)] p-3 text-xs space-y-2">
                  <div className="text-[var(--fg)] leading-relaxed">{ag.reasoning}</div>
                  {ag.citations.length > 0 && (
                    <div className="space-y-1 pt-2 border-t border-[var(--bd)]">
                      <div className="text-[11px] font-medium text-[var(--mut)]">Referenced Evidence</div>
                      {ag.citations.map((c, idx) =>
                        c.startsWith("http") ? (
                          <a
                            key={idx}
                            href={c}
                            target="_blank"
                            rel="noreferrer"
                            className="flex items-center gap-1 text-[var(--acc)] hover:underline break-all"
                          >
                            {c} <ExternalLink className="h-3 w-3 shrink-0" />
                          </a>
                        ) : (
                          <div key={idx} className="case-mono text-[11px] text-[var(--mut)] break-words">
                            {c}
                          </div>
                        )
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
