"use client";

import { useState } from "react";
import { Loader2 } from "lucide-react";
import { HeatmapCompareSlider } from "@/components/HeatmapCompareSlider";
import { TimelinePanel } from "@/components/TimelinePanel";
import { StatusPill, type SemanticTone } from "@/components/ui/WorkbenchPrimitives";
import { getApiBase, runForwardStressTest } from "@/lib/api";
import type { AnalysisReport, ForwardHopResult, SignalReading } from "@/lib/types";

function getSignalStatusBadge(reading: SignalReading["reading"]): {
  label: string;
  tone: SemanticTone;
  bar: string;
} {
  if (reading === "flag") {
    return { label: "Anomalous", tone: "danger", bar: "bg-[var(--red)]" };
  }
  if (reading === "unclear") {
    return { label: "Elevated", tone: "warn", bar: "bg-[var(--amb)]" };
  }
  return { label: "Normal", tone: "ok", bar: "bg-[var(--grn)]" };
}

export function ForensicCompareSlider({
  report,
  initialHop = 0
}: {
  report: AnalysisReport;
  initialHop?: number;
}) {
  const [selectedHop, setSelectedHop] = useState(initialHop);
  const [hopsData, setHopsData] = useState<ForwardHopResult[]>(report.forward_stress_test || []);
  const [stressLoading, setStressLoading] = useState(false);
  const [stressError, setStressError] = useState<string | null>(null);

  const apiBase = getApiBase();
  const resolveApiUrl = (rawUrl?: string | null) =>
    rawUrl ? rawUrl.replace(/^https?:\/\/(localhost|127\.0\.0\.1):8000/, apiBase) : null;

  async function handleHopSelect(hop: number) {
    setSelectedHop(hop);
    setStressError(null);
    if (hop === 0 || hopsData.some((h) => h.hop === hop)) return;
    setStressLoading(true);
    try {
      const results = await runForwardStressTest(report.id);
      setHopsData(results);
    } catch (err) {
      setStressError(err instanceof Error ? err.message : "Could not run forwarding stress test.");
    } finally {
      setStressLoading(false);
    }
  }

  const activeHop = selectedHop > 0 ? hopsData.find((h) => h.hop === selectedHop) : null;
  const matrix: SignalReading[] = activeHop ? activeHop.signals : report.verdict.signal_matrix;
  const previewUrl = resolveApiUrl(report.visual.original_preview_url);
  const hasVisual = Boolean(previewUrl);
  const hasAudio = report.audio.analyzed && report.audio.has_audio_stream;

  return (
    <div className="space-y-4 min-w-0">
      {hasVisual && previewUrl && (
        <HeatmapCompareSlider
          originalUrl={previewUrl}
          saliencyUrl={resolveApiUrl(report.visual.saliency_url)}
          elaUrl={resolveApiUrl(report.visual.ela_url)}
          fftUrl={resolveApiUrl(report.visual.fft_url)}
          mlScore={report.visual.ml_fake_probability}
          elaScore={report.visual.ela_anomaly_score}
          fftScore={report.visual.fft_anomaly_score}
        />
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 min-w-0">
        {report.media_type !== "text" && (
          <div className="case-card p-4 space-y-3 min-w-0">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-[var(--fg)] m-0">WhatsApp Forwarding Stress Test</h3>
              {stressLoading && (
                <span className="inline-flex items-center gap-1 text-xs text-[var(--acc)]">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" /> Re-encoding
                </span>
              )}
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
              {[
                [0, "Original"],
                [1, "1x Forward"],
                [2, "2x Forward"],
                [3, "3x Forward"]
              ].map(([hopVal, lbl]) => (
                <button
                  key={hopVal}
                  type="button"
                  disabled={stressLoading}
                  aria-pressed={selectedHop === hopVal}
                  onClick={() => handleHopSelect(Number(hopVal))}
                  className={`cursor-pointer rounded-md border px-2 py-1.5 text-xs font-medium transition-colors ${
                    selectedHop === hopVal
                      ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                      : "border-[var(--bd)] bg-[var(--sub)] text-[var(--mut)] hover:text-[var(--fg)]"
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>
            <p className="text-xs text-[var(--mut)] m-0 leading-relaxed">
              {selectedHop === 0
                ? "Inspecting original submitted quality. Select 1x–3x forwards to measure how real messaging compression degrades forensic traces."
                : activeHop
                ? `After ${selectedHop} real re-compression hop(s) (${activeHop.resolution_note}): signal agreement shifted to ${Math.round(
                    activeHop.signal_agreement
                  )}% and provenance integrity dropped to ${Math.round(activeHop.provenance_integrity)}%.`
                : "Running re-compression battery on media file."}
            </p>
            {stressError && <div className="text-xs text-[var(--red)]">{stressError}</div>}
          </div>
        )}

        <div className="case-card p-4 space-y-3 min-w-0">
          <h3 className="text-sm font-semibold text-[var(--fg)] m-0">Forensic Signal Breakdown</h3>
          {matrix.length === 0 ? (
            <p className="text-xs text-[var(--mut)] m-0">No quantitative media signals run for text-only submissions.</p>
          ) : (
            <div className="space-y-3">
              {matrix.map((row) => {
                const st = getSignalStatusBadge(row.reading);
                const barWidth = Math.max(6, Math.min(100, Math.round(row.score * 100)));
                return (
                  <div key={row.name} className="space-y-1">
                    <div className="flex items-center justify-between text-xs gap-2">
                      <span className="font-medium text-[var(--fg)] truncate">{row.name}</span>
                      <StatusPill tone={st.tone}>{st.label}</StatusPill>
                    </div>
                    <div className="h-1.5 w-full rounded-full bg-[var(--bd)] overflow-hidden">
                      <div className={`h-full ${st.bar} transition-all duration-300`} style={{ width: `${barWidth}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {report.visual.gemini_visual_verdict && (
            <div className="pt-3 border-t border-[var(--bd)] space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-semibold text-[var(--fg)]">Gemini 2.5 Visual Inspection</span>
                <div className="flex items-center gap-2">
                  {report.visual.gemini_visual_category && (
                    <span className="case-mono text-[11px] text-[var(--mut)]">
                      {report.visual.gemini_visual_category.replaceAll("_", " ")}
                    </span>
                  )}
                  <StatusPill
                    tone={
                      report.visual.gemini_visual_verdict === "fake"
                        ? "danger"
                        : report.visual.gemini_visual_verdict === "real"
                        ? "ok"
                        : "warn"
                    }
                  >
                    {report.visual.gemini_visual_verdict.toUpperCase()}
                    {report.visual.gemini_visual_probability !== null && report.visual.gemini_visual_probability !== undefined
                      ? ` · ${Math.round(report.visual.gemini_visual_probability * 100)}%`
                      : ""}
                  </StatusPill>
                </div>
              </div>
              {report.visual.gemini_visual_summary && (
                <p className="text-xs text-[var(--mut)] m-0 leading-relaxed">
                  {report.visual.gemini_visual_summary}
                </p>
              )}
              {report.visual.gemini_visual_artifacts && report.visual.gemini_visual_artifacts.length > 0 && (
                <ul className="m-0 pl-4 space-y-1 text-xs text-[var(--mut)]">
                  {report.visual.gemini_visual_artifacts.slice(0, 4).map((cue, idx) => (
                    <li key={idx}>{cue}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>

      {(report.visual.frame_timeline.length > 0 || hasAudio) && (
        <TimelinePanel
          mediaType={report.media_type}
          sourceMediaUrl={resolveApiUrl(report.source_media_url)}
          visual={{
            ...report.visual,
            frame_timeline: report.visual.frame_timeline.map((f) => ({
              ...f,
              thumbnail_url: resolveApiUrl(f.thumbnail_url) || f.thumbnail_url,
              ela_url: resolveApiUrl(f.ela_url),
              heatmap_url: resolveApiUrl(f.heatmap_url)
            }))
          }}
          audio={{
            ...report.audio,
            spectrogram_url: resolveApiUrl(report.audio.spectrogram_url)
          }}
        />
      )}
    </div>
  );
}
