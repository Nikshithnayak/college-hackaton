"use client";

import { Suspense, useEffect, useState } from "react";
import {
  AlertCircle,
  FileImage,
  GitCompare,
  Loader2,
  RotateCcw,
  ShieldAlert,
  ZoomIn,
  ZoomOut
} from "lucide-react";
import { MetricTile, PageHeader, StatusPill } from "@/components/ui/WorkbenchPrimitives";
import { compareMediaFiles, fetchRecentReports, getApiBase } from "@/lib/api";
import type { CompareResult, ReportSummary } from "@/lib/types";

function CompareWorkspace() {
  const [recentImageCases, setRecentImageCases] = useState<ReportSummary[]>([]);
  const [refMode, setRefMode] = useState<"upload" | "case">("upload");
  const [selectedCaseId, setSelectedCaseId] = useState<string>("");
  const [fileA, setFileA] = useState<File | null>(null);
  const [fileB, setFileB] = useState<File | null>(null);
  const [running, setRunning] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [result, setResult] = useState<CompareResult | null>(null);

  const [zoom, setZoom] = useState<number>(1);
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [dragging, setDragging] = useState<{ startX: number; startY: number } | null>(null);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const cParam = new URLSearchParams(window.location.search).get("case");
      if (cParam) {
        setRefMode("case");
        setSelectedCaseId(cParam);
      }
    }
    fetchRecentReports(20, undefined, undefined, "image")
      .then((items) => setRecentImageCases(items))
      .catch(() => {});
  }, []);

  async function handleRunCompare(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    if (!fileB) {
      setErrorMsg("Upload suspect copy B to compare.");
      return;
    }
    if (refMode === "upload" && !fileA) {
      setErrorMsg("Upload reference image A or pick an archived Case ID.");
      return;
    }
    if (refMode === "case" && !selectedCaseId.trim()) {
      setErrorMsg("Select a saved Case ID for Reference A.");
      return;
    }

    setRunning(true);
    try {
      const res = await compareMediaFiles({
        fileA: refMode === "upload" ? fileA : null,
        caseIdA: refMode === "case" ? selectedCaseId : null,
        fileB
      });
      setResult(res);
      setZoom(1);
      setPan({ x: 0, y: 0 });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to compare images.");
    } finally {
      setRunning(false);
    }
  }

  const apiBase = getApiBase();
  const resolveApiUrl = (rawUrl: string) =>
    rawUrl.replace(/^https?:\/\/(localhost|127\.0\.0\.1):8000/, apiBase);

  const deltaSummaryText = result
    ? result.changed_area_pct >= 20
      ? `${result.changed_area_pct.toFixed(1)}% pixel delta concentrated across edited or reframed regions.`
      : result.changed_area_pct >= 3
      ? `${result.changed_area_pct.toFixed(1)}% moderate pixel delta consistent with cropping, overlays, or localized edits.`
      : `Low structural pixel shift (${result.changed_area_pct.toFixed(1)}%); variance is consistent with standard re-encoding.`
    : "";

  const imgTransformStyle = {
    transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
    transformOrigin: "center center"
  };

  return (
    <div className="space-y-5 min-w-0">
      <PageHeader
        eyebrow="Structural Diff & Perceptual Shift"
        title="Compare Media"
        description="Inspect an original or saved image side by side against a cropped, forwarded, or modified copy with locked zoom and pan."
        actions={
          <StatusPill tone="neutral" className="case-mono">
            SSIM · 64-bit dHash · PSNR · C2PA
          </StatusPill>
        }
      />

      <form onSubmit={handleRunCompare} className="case-card p-5 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-4 space-y-3 min-w-0">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-medium text-[var(--mut)]">Reference Copy (A)</span>
              <div className="inline-flex rounded-md border border-[var(--bd)] bg-[var(--card)] p-0.5 text-[11px] font-medium">
                <button
                  type="button"
                  onClick={() => setRefMode("upload")}
                  className={`cursor-pointer rounded px-2.5 py-1 transition-colors ${
                    refMode === "upload" ? "bg-[var(--ink)] text-[var(--bg)]" : "text-[var(--mut)] hover:text-[var(--fg)]"
                  }`}
                >
                  Upload File
                </button>
                <button
                  type="button"
                  onClick={() => setRefMode("case")}
                  className={`cursor-pointer rounded px-2.5 py-1 transition-colors ${
                    refMode === "case" ? "bg-[var(--ink)] text-[var(--bg)]" : "text-[var(--mut)] hover:text-[var(--fg)]"
                  }`}
                >
                  Saved Case
                </button>
              </div>
            </div>

            {refMode === "upload" ? (
              <label className="flex flex-col items-center justify-center rounded-lg border border-dashed border-[var(--bd-strong)] bg-[var(--card)] p-5 text-center cursor-pointer hover:border-[var(--acc)] transition-colors">
                <FileImage className="h-5 w-5 text-[var(--acc)] mb-1.5" aria-hidden="true" />
                <span className="text-xs font-medium text-[var(--fg)] truncate max-w-full">
                  {fileA ? fileA.name : "Choose Reference Image A"}
                </span>
                <span className="text-[11px] text-[var(--mut)] mt-0.5">PNG, JPG, WebP</span>
                <input
                  id="compare-ref-a-file"
                  name="compareRefAFile"
                  type="file"
                  accept="image/*"
                  aria-label="Choose Reference Image A"
                  className="hidden"
                  onChange={(e) => setFileA(e.target.files?.[0] || null)}
                />
              </label>
            ) : (
              <div className="space-y-2">
                <select
                  id="compare-case-select"
                  name="compareCaseSelect"
                  value={selectedCaseId}
                  onChange={(e) => setSelectedCaseId(e.target.value)}
                  aria-label="Select saved case as Reference A"
                  className="w-full rounded-lg border border-[var(--bd)] bg-[var(--card)] px-3 py-2 text-xs text-[var(--fg)] focus:border-[var(--acc)] focus:outline-none"
                >
                  <option value="">-- Choose an audited image case --</option>
                  {recentImageCases.map((c) => (
                    <option key={c.id} value={c.id}>
                      #{c.id} · {(c.input_caption || c.verdict_stamp || "Image case").slice(0, 46)}
                    </option>
                  ))}
                </select>
                <input
                  id="compare-case-id"
                  name="compareCaseId"
                  type="text"
                  aria-label="Case ID for Reference A"
                  value={selectedCaseId}
                  onChange={(e) => setSelectedCaseId(e.target.value)}
                  placeholder="Or paste Case ID directly"
                  className="case-mono w-full rounded-lg border border-[var(--bd)] bg-[var(--card)] px-3 py-1.5 text-xs text-[var(--fg)] focus:border-[var(--acc)] focus:outline-none"
                />
              </div>
            )}
          </div>

          <div className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-4 space-y-3 min-w-0">
            <div className="flex items-center justify-between gap-2 min-h-[26px]">
              <span className="text-xs font-medium text-[var(--mut)]">Suspect Copy (B)</span>
              <span className="case-mono text-[11px] text-[var(--mut)]">Forwarded or edited asset</span>
            </div>
            <label className="flex flex-col items-center justify-center rounded-lg border border-dashed border-[var(--bd-strong)] bg-[var(--card)] p-5 text-center cursor-pointer hover:border-[var(--acc)] transition-colors">
              <FileImage className="h-5 w-5 text-[var(--amb)] mb-1.5" aria-hidden="true" />
              <span className="text-xs font-medium text-[var(--fg)] truncate max-w-full">
                {fileB ? fileB.name : "Choose Suspect Image B"}
              </span>
              <span className="text-[11px] text-[var(--mut)] mt-0.5">PNG, JPG, WebP</span>
              <input
                id="compare-copy-b-file"
                name="compareCopyBFile"
                type="file"
                accept="image/*"
                aria-label="Choose Suspect Image B"
                className="hidden"
                onChange={(e) => setFileB(e.target.files?.[0] || null)}
              />
            </label>
          </div>
        </div>

        {errorMsg && (
          <div
            role="alert"
            className="flex items-center gap-2 rounded-lg border border-[var(--red)] bg-[var(--red-soft)] p-2.5 text-xs text-[var(--red)]"
          >
            <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{errorMsg}</span>
          </div>
        )}

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={running}
            className="cursor-pointer inline-flex items-center justify-center gap-2 rounded-lg bg-[var(--ink)] px-5 py-2 text-xs sm:text-sm font-medium text-[var(--bg)] hover:opacity-90 disabled:opacity-50 transition-opacity"
          >
            {running ? <Loader2 className="h-4 w-4 animate-spin" /> : <GitCompare className="h-4 w-4" />}
            {running ? "Comparing Images" : "Run Pixel Comparison"}
          </button>
        </div>
      </form>

      {result && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <MetricTile label="Structural Match (SSIM)" value={`${(result.ssim_score * 100).toFixed(1)}%`} />
            <MetricTile label="Perceptual Distance" value={`${result.dhash_hamming_distance ?? "N/A"} / 64`} sub="dHash bits" />
            <MetricTile
              label="Changed Pixel Area"
              value={`${result.changed_area_pct.toFixed(1)}%`}
              tone={result.changed_area_pct >= 20 ? "danger" : result.changed_area_pct >= 5 ? "warn" : "ok"}
            />
            <MetricTile label="Signal Fidelity (PSNR)" value={`${result.psnr_db.toFixed(1)} dB`} />
          </div>

          <div className="case-card p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="text-xs font-medium text-[var(--mut)]">Structural Assessment</div>
                <div className="text-lg font-semibold text-[var(--fg)] mt-0.5">{result.similarity_verdict}</div>
                <p className="text-xs text-[var(--mut)] m-0 mt-1">{deltaSummaryText}</p>
              </div>
              <StatusPill tone="neutral" className="case-mono">
                #{result.compare_id}
              </StatusPill>
            </div>

            {result.notes.length > 0 && (
              <div className="rounded-lg border border-[var(--amb)]/40 bg-[var(--amb-soft)] p-3 space-y-1 text-xs">
                {result.notes.map((n, i) => (
                  <div key={i} className="flex items-start gap-2 text-[var(--fg)]">
                    <ShieldAlert className="h-3.5 w-3.5 text-[var(--amb)] shrink-0 mt-0.5" aria-hidden="true" />
                    <span>{n}</span>
                  </div>
                ))}
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--bd)] text-xs">
              <span className="text-[var(--mut)]">
                Locked Viewport Inspection: drag any frame below while zoomed to pan all three
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.max(1, Number((z - 0.5).toFixed(1))))}
                  aria-label="Zoom out all frames"
                  className="cursor-pointer rounded-md border border-[var(--bd)] bg-[var(--card)] px-2 py-1 hover:border-[var(--acc)]"
                >
                  <ZoomOut className="h-3.5 w-3.5" />
                </button>
                <span className="case-mono px-2 tabular-nums font-medium">{zoom.toFixed(1)}x</span>
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.min(4, Number((z + 0.5).toFixed(1))))}
                  aria-label="Zoom in all frames"
                  className="cursor-pointer rounded-md border border-[var(--bd)] bg-[var(--card)] px-2 py-1 hover:border-[var(--acc)]"
                >
                  <ZoomIn className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setZoom(1);
                    setPan({ x: 0, y: 0 });
                  }}
                  aria-label="Reset zoom and pan"
                  className="cursor-pointer inline-flex items-center gap-1 rounded-md border border-[var(--bd)] bg-[var(--card)] px-2.5 py-1 hover:border-[var(--bd-strong)]"
                >
                  <RotateCcw className="h-3 w-3" /> Reset
                </button>
              </div>
            </div>

            <div
              onMouseDown={(e) => setDragging({ startX: e.clientX - pan.x, startY: e.clientY - pan.y })}
              onMouseMove={(e) => {
                if (!dragging || zoom <= 1) return;
                setPan({ x: e.clientX - dragging.startX, y: e.clientY - dragging.startY });
              }}
              onMouseUp={() => setDragging(null)}
              onMouseLeave={() => setDragging(null)}
              className={`grid grid-cols-1 md:grid-cols-3 gap-3 ${zoom > 1 ? "cursor-grab active:cursor-grabbing" : ""}`}
            >
              <div className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-2.5 space-y-2 min-w-0">
                <div className="flex items-center justify-between text-xs font-medium gap-2">
                  <span className="truncate">{result.file_a_name}</span>
                  <span className="case-mono text-[var(--mut)] shrink-0">{result.file_a_dims}</span>
                </div>
                <div className="overflow-hidden rounded border border-[var(--bd)] bg-black/5 aspect-[4/3]">
                  <img
                    src={resolveApiUrl(result.preview_a_url)}
                    alt="Reference Copy A"
                    draggable={false}
                    style={imgTransformStyle}
                    className="w-full h-full object-contain transition-transform duration-75"
                  />
                </div>
                <div className="case-mono text-[11px] text-[var(--mut)] flex justify-between">
                  <span>ML Fake: {(result.file_a_fake_prob * 100).toFixed(1)}%</span>
                  <span>C2PA: {result.provenance_a.c2pa_status}</span>
                </div>
              </div>

              <div className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-2.5 space-y-2 min-w-0">
                <div className="flex items-center justify-between text-xs font-medium gap-2">
                  <span className="truncate">{result.file_b_name}</span>
                  <span className="case-mono text-[var(--mut)] shrink-0">{result.file_b_dims}</span>
                </div>
                <div className="overflow-hidden rounded border border-[var(--bd)] bg-black/5 aspect-[4/3]">
                  <img
                    src={resolveApiUrl(result.preview_b_url)}
                    alt="Suspect Copy B"
                    draggable={false}
                    style={imgTransformStyle}
                    className="w-full h-full object-contain transition-transform duration-75"
                  />
                </div>
                <div className="case-mono text-[11px] text-[var(--mut)] flex justify-between">
                  <span>ML Fake: {(result.file_b_fake_prob * 100).toFixed(1)}%</span>
                  <span>C2PA: {result.provenance_b.c2pa_status}</span>
                </div>
              </div>

              <div className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-2.5 space-y-2 min-w-0">
                <div className="flex items-center justify-between text-xs font-medium gap-2">
                  <span>Pixel Diff Heatmap</span>
                  <span className="case-mono text-[var(--amb)] shrink-0">{result.changed_area_pct}% delta</span>
                </div>
                <div className="overflow-hidden rounded border border-[var(--bd)] bg-black/90 aspect-[4/3]">
                  <img
                    src={resolveApiUrl(result.diff_heatmap_url)}
                    alt="Pixel difference heatmap"
                    draggable={false}
                    style={imgTransformStyle}
                    className="w-full h-full object-contain transition-transform duration-75"
                  />
                </div>
                <div className="case-mono text-[11px] text-[var(--mut)] truncate">
                  dHash A: {result.dhash_a || "N/A"} · B: {result.dhash_b || "N/A"}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function ComparePage() {
  return (
    <Suspense fallback={<div className="py-12 text-center text-sm text-[var(--mut)]">Loading Compare Media</div>}>
      <CompareWorkspace />
    </Suspense>
  );
}
