"use client";

import Link from "next/link";
import { ArrowRight, ChevronRight, FileAudio, FileImage, FileText, FileVideo, FolderOpen } from "lucide-react";
import { getApiBase } from "@/lib/api";
import { StatusPill, formatShortDate, parseSubmittedContext } from "@/components/ui/WorkbenchPrimitives";
import type { ReportSummary } from "@/lib/types";

function resolveMediaThumb(url?: string | null): string | null {
  if (!url) return null;
  if (url.startsWith("http://") || url.startsWith("https://")) return url;
  return `${getApiBase()}${url.startsWith("/") ? "" : "/"}${url}`;
}

function toUnit(v?: number | null): number | null {
  if (v === null || v === undefined || Number.isNaN(v)) return null;
  if (v > 1) return Math.max(0, Math.min(1, v / 100));
  return Math.max(0, Math.min(1, v));
}

function getDualAxisSummary(rep: ReportSummary) {
  const mScore = toUnit(rep.media_authenticity_score);
  const cScore = toUnit(rep.claim_veracity_score);
  const mPct = mScore !== null ? Math.round(mScore * 100) : null;
  const cPct = cScore !== null ? Math.round(cScore * 100) : null;

  const mediaStatus =
    mPct === null
      ? { label: "Unverified", tone: "neutral" as const }
      : mPct >= 72
      ? { label: `${mPct}% High`, tone: "danger" as const }
      : mPct >= 45
      ? { label: `${mPct}% Med`, tone: "warn" as const }
      : { label: `${mPct}% Low`, tone: "ok" as const };

  const claimStatus =
    cPct === null
      ? { label: "No claim", tone: "neutral" as const }
      : cPct >= 72
      ? { label: `${cPct}% High`, tone: "danger" as const }
      : cPct >= 45
      ? { label: `${cPct}% Med`, tone: "warn" as const }
      : { label: `${cPct}% Low`, tone: "ok" as const };

  return { mediaStatus, claimStatus };
}

function ModalityGlyph({ type }: { type: string }) {
  if (type === "video") return <FileVideo className="h-3.5 w-3.5 text-[var(--mut)]" />;
  if (type === "audio") return <FileAudio className="h-3.5 w-3.5 text-[var(--mut)]" />;
  if (type === "image") return <FileImage className="h-3.5 w-3.5 text-[var(--mut)]" />;
  return <FileText className="h-3.5 w-3.5 text-[var(--mut)]" />;
}

export function RecentInvestigationsStrip({
  reports,
  activeReportId,
  onSelectReport,
  loading = false
}: {
  reports: ReportSummary[];
  activeReportId?: string | null;
  onSelectReport: (id: string) => void;
  loading?: boolean;
}) {
  if (loading) {
    return (
      <section className="space-y-2 min-w-0" aria-label="Recent dossiers loading">
        <div className="text-xs font-medium text-[var(--mut)]">Recent dossiers</div>
        <div className="case-card divide-y divide-[var(--bd)] overflow-hidden">
          {[0, 1, 2].map((i) => (
            <div key={i} className="px-3.5 py-3 flex items-center gap-3">
              <div className="h-8 w-8 rounded bg-[var(--sub)] animate-pulse" />
              <div className="flex-1 space-y-1.5">
                <div className="h-3 w-2/5 rounded bg-[var(--sub)] animate-pulse" />
                <div className="h-2.5 w-1/3 rounded bg-[var(--sub)] animate-pulse" />
              </div>
            </div>
          ))}
        </div>
      </section>
    );
  }

  if (!reports || reports.length === 0) {
    return (
      <section className="space-y-2 min-w-0" aria-label="Recent dossiers">
        <div className="text-xs font-medium text-[var(--mut)]">Recent dossiers</div>
        <div className="case-card px-4 py-5 flex items-center gap-3">
          <div className="h-9 w-9 rounded-md border border-[var(--bd)] bg-[var(--sub)] flex items-center justify-center shrink-0">
            <FolderOpen className="h-4 w-4 text-[var(--mut)]" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <div className="text-sm font-medium text-[var(--fg)]">No investigations yet</div>
            <p className="m-0 mt-0.5 text-xs text-[var(--mut)]">
              Start above to create your first saved dossier.
            </p>
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="space-y-2 min-w-0">
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className="font-medium text-[var(--mut)]">Recent dossiers</span>
        <Link
          href="/cases"
          className="inline-flex items-center gap-1 font-medium text-[var(--fg-sec)] hover:text-[var(--fg)] transition-colors"
        >
          <span>View archive</span>
          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      </div>

      <div className="case-card divide-y divide-[var(--bd)] overflow-hidden">
        {reports.slice(0, 3).map((rep) => {
          const parsed = parseSubmittedContext(rep.input_caption);
          const title = parsed.primaryClaim || `${rep.media_type} inspection`;
          const thumbSrc = resolveMediaThumb(rep.thumbnail_url);
          const dual = getDualAxisSummary(rep);
          const isSelected = activeReportId === rep.id;

          return (
            <button
              key={rep.id}
              type="button"
              onClick={() => onSelectReport(rep.id)}
              className={`w-full cursor-pointer px-3.5 py-2.5 text-left flex items-center justify-between gap-3 transition-colors min-w-0 ${
                isSelected ? "bg-[var(--sub)]" : "hover:bg-[var(--sub)]/60"
              }`}
            >
              <div className="flex items-center gap-3 min-w-0 flex-1">
                {thumbSrc ? (
                  <img
                    src={thumbSrc}
                    alt={title}
                    className="h-8 w-8 rounded border border-[var(--bd)] object-cover shrink-0 bg-[var(--sub)]"
                  />
                ) : (
                  <div className="h-8 w-8 rounded border border-[var(--bd)] bg-[var(--sub)] flex items-center justify-center shrink-0">
                    <ModalityGlyph type={rep.media_type} />
                  </div>
                )}

                <div className="min-w-0 flex-1">
                  <div className="text-xs sm:text-[13px] font-medium text-[var(--fg)] truncate">
                    {title}
                  </div>
                  <div className="flex items-center gap-1.5 text-[11px] text-[var(--mut)] mt-0.5">
                    <span className="case-mono">#{rep.id}</span>
                    <span>·</span>
                    <span>{rep.media_type}</span>
                    <span>·</span>
                    <span className="case-mono">{formatShortDate(rep.created_at)}</span>
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-1.5 shrink-0">
                <StatusPill tone={dual.mediaStatus.tone} className="hidden sm:inline-flex">
                  Media: {dual.mediaStatus.label}
                </StatusPill>
                {rep.claim_veracity_score !== null && rep.claim_veracity_score !== undefined ? (
                  <StatusPill tone={dual.claimStatus.tone}>
                    {dual.claimStatus.label}
                  </StatusPill>
                ) : (
                  <StatusPill tone="neutral">Deepfake scan</StatusPill>
                )}
                <ChevronRight className="h-3.5 w-3.5 text-[var(--mut)]" aria-hidden="true" />
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}
