"use client";

import { useMemo, useState } from "react";
import { CalendarClock, ExternalLink, Filter } from "lucide-react";
import { StatusPill, type SemanticTone } from "@/components/ui/WorkbenchPrimitives";
import type { AnalysisReport, GroundedSource } from "@/lib/types";

function getReliabilityMeta(src: GroundedSource): {
  label: "Fact-Check Debunk" | "Primary News" | "Archive / Reference" | "Unverified Social Post";
  tone: SemanticTone;
} {
  if (src.source_kind === "factcheck_api" || src.source_kind === "rss") {
    return { label: "Fact-Check Debunk", tone: "danger" };
  }
  if (src.source_kind === "gdelt" || src.source_kind === "google_search" || src.source_kind === "exa") {
    return { label: "Primary News", tone: "info" };
  }
  if (src.source_kind === "wikipedia" || src.source_kind === "commons" || src.source_kind === "wayback") {
    return { label: "Archive / Reference", tone: "ok" };
  }
  return { label: "Unverified Social Post", tone: "warn" };
}

export function EvidenceTimeline({ report }: { report: AnalysisReport }) {
  const [filterKind, setFilterKind] = useState<string>("All");

  const timelineNodes = useMemo(() => {
    const nodes: Array<{ step: string; dateLabel: string; detail: string }> = [];
    const exifDate =
      report.provenance.exif_summary.DateTimeOriginal ||
      report.provenance.exif_summary.CreateDate ||
      report.provenance.exif_summary.creation_time;

    if (exifDate) {
      nodes.push({
        step: "Earliest File Capture / Metadata",
        dateLabel: String(exifDate),
        detail: "Recorded inside embedded camera or container headers."
      });
    }
    const dateReceipt = report.receipts.find((r) => r.id === "R-DATE");
    if (dateReceipt) {
      nodes.push({
        step: "Historical Date Mismatch Check",
        dateLabel: "Pre-claim",
        detail: dateReceipt.explanation
      });
    }
    const waybackSrc = report.claims.sources.find((s) => s.source_kind === "wayback");
    if (waybackSrc) {
      nodes.push({
        step: "Internet Archive Snapshot",
        dateLabel: "Archived",
        detail: waybackSrc.title
      });
    }
    nodes.push({
      step: "Current Submission & External Retrieval",
      dateLabel: new Date(report.created_at).toLocaleString(),
      detail: `Audited across ${report.claims.sources.length} retrieved external source(s).`
    });
    return nodes;
  }, [report]);

  const filteredSources = report.claims.sources.filter((s) => {
    if (filterKind === "All") return true;
    return getReliabilityMeta(s).label === filterKind;
  });

  return (
    <div className="space-y-4 min-w-0">
      <div className="case-card p-4 space-y-3 min-w-0">
        <h3 className="text-sm font-semibold text-[var(--fg)] flex items-center gap-2 m-0">
          <CalendarClock className="h-4 w-4 text-[var(--acc)]" aria-hidden="true" />
          Chronological Evidence Timeline
        </h3>
        <div className="space-y-3 pl-3 border-l-2 border-[var(--bd)]">
          {timelineNodes.map((n, i) => (
            <div key={i} className="space-y-0.5 pl-2">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-semibold text-[var(--fg)]">{n.step}</span>
                <span className="case-mono text-[11px] text-[var(--acc)]">{n.dateLabel}</span>
              </div>
              <p className="text-xs text-[var(--mut)] m-0">{n.detail}</p>
            </div>
          ))}
        </div>
      </div>

      <div className="case-card p-4 space-y-3 min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-[var(--fg)] m-0">
            Web &amp; Fact-Check Sources ({filteredSources.length})
          </h3>
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <Filter className="h-3.5 w-3.5 text-[var(--mut)]" aria-hidden="true" />
            {["All", "Fact-Check Debunk", "Primary News", "Archive / Reference", "Unverified Social Post"].map(
              (k) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setFilterKind(k)}
                  className={`cursor-pointer rounded-md border px-2.5 py-1 text-xs font-medium ${
                    filterKind === k
                      ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]"
                      : "border-[var(--bd)] bg-[var(--sub)] text-[var(--mut)] hover:text-[var(--fg)]"
                  }`}
                >
                  {k}
                </button>
              )
            )}
          </div>
        </div>

        {filteredSources.length === 0 ? (
          <p className="text-xs text-[var(--mut)] m-0">
            No sources matched this reliability filter for this submission.
          </p>
        ) : (
          <div className="space-y-2">
            {filteredSources.map((src, idx) => {
              const meta = getReliabilityMeta(src);
              return (
                <a
                  key={idx}
                  href={src.url}
                  target="_blank"
                  rel="noreferrer"
                  className="block rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-3 hover:border-[var(--acc)] transition-colors min-w-0"
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-xs font-semibold text-[var(--fg)] break-words">{src.title}</span>
                    <ExternalLink className="h-3.5 w-3.5 text-[var(--acc)] shrink-0" aria-hidden="true" />
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px]">
                    <StatusPill tone={meta.tone}>{meta.label}</StatusPill>
                    {src.publisher && <span className="text-[var(--mut)]">{src.publisher}</span>}
                    {src.rating && <StatusPill tone="warn">{src.rating}</StatusPill>}
                  </div>
                  {src.snippet && <p className="mt-1.5 mb-0 text-xs text-[var(--mut)] line-clamp-2">{src.snippet}</p>}
                </a>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
