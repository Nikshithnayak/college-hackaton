"use client";

import { useState } from "react";
import { Eye, Layers, ScanEye } from "lucide-react";

interface HeatmapCompareSliderProps {
  originalUrl?: string | null;
  saliencyUrl?: string | null;
  elaUrl?: string | null;
  fftUrl?: string | null;
  mlScore?: number | null;
  elaScore?: number | null;
  fftScore?: number | null;
}

type Mode = "saliency" | "ela" | "fft";

export function HeatmapCompareSlider({
  originalUrl,
  saliencyUrl,
  elaUrl,
  fftUrl,
  mlScore,
  elaScore,
  fftScore
}: HeatmapCompareSliderProps) {
  const defaultMode: Mode = saliencyUrl ? "saliency" : elaUrl ? "ela" : "fft";
  const [mode, setMode] = useState<Mode>(defaultMode);
  const [sliderPos, setSliderPos] = useState<number>(52);

  if (!originalUrl) return null;

  const activeOverlay =
    mode === "saliency" ? saliencyUrl : mode === "ela" ? elaUrl : fftUrl;

  return (
    <div className="case-card p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="case-sans text-[13px] font-medium text-[var(--mut)] flex items-center gap-1.5 m-0">
            <Eye className="h-3.5 w-3.5 text-[var(--acc)]" aria-hidden="true" />
            Forensic overlay comparison
          </h3>
        </div>

        <div className="case-sans flex flex-wrap gap-1.5">
          {saliencyUrl && (
            <button
              type="button"
              aria-pressed={mode === "saliency"}
              onClick={() => setMode("saliency")}
              className={`cursor-pointer inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                mode === "saliency"
                  ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                  : "border-[var(--bd)] bg-[var(--card)] text-[var(--fg)]"
              }`}
            >
              <ScanEye className="h-3 w-3" aria-hidden="true" />
              Focus map {mlScore != null ? `(${(mlScore * 100).toFixed(0)}%)` : ""}
            </button>
          )}
          {elaUrl && (
            <button
              type="button"
              aria-pressed={mode === "ela"}
              onClick={() => setMode("ela")}
              className={`cursor-pointer inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                mode === "ela"
                  ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                  : "border-[var(--bd)] bg-[var(--card)] text-[var(--fg)]"
              }`}
            >
              <Layers className="h-3 w-3" aria-hidden="true" />
              Compression ({elaScore != null ? `${elaScore.toFixed(0)}/100` : "ELA"})
            </button>
          )}
          {fftUrl && (
            <button
              type="button"
              aria-pressed={mode === "fft"}
              onClick={() => setMode("fft")}
              className={`cursor-pointer inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                mode === "fft"
                  ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                  : "border-[var(--bd)] bg-[var(--card)] text-[var(--fg)]"
              }`}
            >
              Frequency ({fftScore != null ? `${fftScore.toFixed(0)}/100` : "FFT"})
            </button>
          )}
        </div>
      </div>

      {mode === "fft" && fftUrl ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div className="rounded-lg overflow-hidden border border-[var(--bd)] bg-black/5">
            <div className="case-sans px-2.5 py-1 text-[11px] font-medium text-[var(--mut)] border-b border-[var(--bd)]">
              Original Image / Frame
            </div>
            <img src={originalUrl} alt="Original" className="w-full max-h-[320px] object-contain mx-auto" />
          </div>
          <div className="rounded-lg overflow-hidden border border-[var(--bd)] bg-black/5">
            <div className="case-sans px-2.5 py-1 text-[11px] font-medium text-[var(--mut)] border-b border-[var(--bd)]">
              2D FFT Frequency Spectrum
            </div>
            <img src={fftUrl} alt="2D FFT Spectrum" className="w-full max-h-[320px] object-contain mx-auto" />
          </div>
        </div>
      ) : activeOverlay ? (
        <div className="space-y-2.5">
          <div className="relative w-full overflow-hidden rounded-lg border border-[var(--bd)] bg-black/5 select-none">
            <img
              src={originalUrl}
              alt="Original preview"
              className="block w-full max-h-[360px] object-contain mx-auto"
            />
            <div
              className="absolute inset-0 overflow-hidden"
              style={{ clipPath: `inset(0 ${100 - sliderPos}% 0 0)` }}
            >
              <img
                src={activeOverlay}
                alt="Forensic overlay"
                className="block w-full h-full max-h-[360px] object-contain mx-auto"
              />
            </div>
            <div
              className="pointer-events-none absolute top-0 bottom-0 w-0.5 bg-[var(--acc)]"
              style={{ left: `${sliderPos}%` }}
            />
            <span className="case-sans pointer-events-none absolute top-2.5 left-2.5 rounded bg-[var(--card)]/90 px-2 py-0.5 text-[11px] font-medium text-[var(--acc)] border border-[var(--bd)]">
              {mode === "saliency" ? "Focus map" : "Compression map"}
            </span>
            <span className="case-sans pointer-events-none absolute top-2.5 right-2.5 rounded bg-[var(--card)]/90 px-2 py-0.5 text-[11px] font-semibold text-[var(--fg)] border border-[var(--bd)]">
              Original
            </span>
          </div>

          <div className="case-sans flex items-center gap-3">
            <span className="text-xs text-[var(--mut)] shrink-0">Overlay</span>
            <input
              id="forensic-comparison-slider"
              name="forensicComparisonSlider"
              type="range"
              min={0}
              max={100}
              value={sliderPos}
              onChange={(e) => setSliderPos(Number(e.target.value))}
              aria-label="Comparison slider"
              className="w-full accent-[var(--acc)] cursor-pointer"
            />
            <span className="text-xs text-[var(--mut)] shrink-0">Original</span>
          </div>
        </div>
      ) : (
        <img
          src={originalUrl}
          alt="Analyzed preview"
          className="w-full max-h-[360px] rounded-lg border border-[var(--bd)] object-contain"
        />
      )}
    </div>
  );
}
