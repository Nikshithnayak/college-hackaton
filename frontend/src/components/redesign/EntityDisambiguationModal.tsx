"use client";

import { useEffect, useState } from "react";
import { ArrowRight, CheckCircle2, FileText, Loader2, Search, UserCheck, X } from "lucide-react";
import type { EntityCandidate } from "@/lib/types";

export function EntityDisambiguationModal({
  open,
  query,
  candidates,
  selectedQid,
  onSelectQid,
  onRefineSearch,
  onConfirmPerson,
  onRunAsTextClaim,
  onClose,
  loading
}: {
  open: boolean;
  query: string;
  candidates: EntityCandidate[];
  selectedQid: string | null;
  onSelectQid: (qid: string) => void;
  onRefineSearch: (context: string) => Promise<void>;
  onConfirmPerson: (qid: string, label: string) => Promise<void>;
  onRunAsTextClaim: () => Promise<void>;
  onClose: () => void;
  loading: boolean;
}) {
  const [contextInput, setContextInput] = useState("");
  const [sweepDepth, setSweepDepth] = useState<"fast" | "deep">("fast");

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const chosen = candidates.find((c) => c.qid === selectedQid) || candidates[0];

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="disambig-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px]"
    >
      <div className="case-card w-full max-w-2xl p-5 shadow-xl space-y-4 max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between gap-3 border-b border-[var(--bd)] pb-3">
          <div>
            <h2 id="disambig-title" className="text-base font-semibold text-[var(--fg)] flex items-center gap-2 m-0">
              <UserCheck className="h-4 w-4 text-[var(--acc)]" aria-hidden="true" />
              Confirm subject for &ldquo;{query}&rdquo;
            </h2>
            <p className="text-xs text-[var(--mut)] m-0 mt-1">
              Selecting the exact subject prevents unrelated people with the same name from polluting your results.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close entity confirmation dialog"
            className="cursor-pointer rounded-lg border border-[var(--bd)] p-1 text-[var(--mut)] hover:text-[var(--fg)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Refine Context Strip */}
        <div className="flex flex-wrap gap-2">
          <input
            id="entity-refine-context"
            name="entityRefineContext"
            type="text"
            value={contextInput}
            onChange={(e) => setContextInput(e.target.value)}
            placeholder="Refine with role, party, city, or organization (optional)"
            aria-label="Context refine filter"
            className="flex-1 min-w-[200px] rounded-lg border border-[var(--bd)] bg-[var(--sub)] px-3 py-1.5 text-xs text-[var(--fg)] focus:border-[var(--acc)] focus:outline-none"
          />
          <button
            type="button"
            disabled={loading}
            onClick={() => onRefineSearch(contextInput)}
            className="cursor-pointer inline-flex items-center gap-1 rounded-lg border border-[var(--bd)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--fg)] hover:border-[var(--acc)]"
          >
            {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Search className="h-3.5 w-3.5" />}
            Refine matches
          </button>
        </div>

        {/* Candidate List */}
        {candidates.length === 0 ? (
          <div className="rounded-lg border border-[var(--bd)] bg-[var(--sub)] p-4 text-xs text-[var(--mut)]">
            No distinct Wikidata entity matched &ldquo;{query}&rdquo;. You can analyze it as a general claim below.
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {candidates.map((cand) => {
              const active = chosen?.qid === cand.qid;
              return (
                <button
                  key={cand.qid}
                  type="button"
                  onClick={() => onSelectQid(cand.qid)}
                  className={`cursor-pointer text-left rounded-xl border p-3 flex items-start gap-3 transition-colors ${
                    active
                      ? "border-[var(--acc)] bg-[var(--sub)] ring-1 ring-[var(--acc)]"
                      : "border-[var(--bd)] bg-[var(--card)] hover:border-[var(--mut)]"
                  }`}
                >
                  {cand.thumbnail_url ? (
                    <img
                      src={cand.thumbnail_url}
                      alt={cand.label}
                      referrerPolicy="no-referrer"
                      className="h-12 w-12 rounded-lg object-cover border border-[var(--bd)] shrink-0"
                    />
                  ) : (
                    <div className="h-12 w-12 rounded-lg border border-[var(--bd)] bg-[var(--sub)] flex items-center justify-center text-xs font-medium text-[var(--mut)] shrink-0">
                      ID
                    </div>
                  )}
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-[var(--fg)] truncate">{cand.label}</span>
                      {active && <CheckCircle2 className="h-3.5 w-3.5 text-[var(--acc)] shrink-0" />}
                    </div>
                    <p className="text-[11px] text-[var(--mut)] line-clamp-2 m-0 leading-snug">
                      {cand.description || "Public figure"}
                    </p>
                    <div className="case-mono text-[10px] text-[var(--mut)] flex flex-wrap gap-2">
                      <span className="text-[var(--acc)]">{cand.qid}</span>
                      {cand.country && <span>{cand.country}</span>}
                      {cand.official_x_handle && <span>@{cand.official_x_handle}</span>}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        )}

        {/* Action Footer */}
        <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-[var(--bd)]">
          <div className="flex items-center gap-2 text-xs">
            <span className="text-[var(--mut)]">Depth:</span>
            <button
              type="button"
              onClick={() => setSweepDepth("fast")}
              aria-pressed={sweepDepth === "fast"}
              className={`cursor-pointer rounded border px-2 py-1 text-xs ${
                sweepDepth === "fast" ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]" : "border-[var(--bd)] text-[var(--mut)]"
              }`}
            >
              Standard
            </button>
            <button
              type="button"
              onClick={() => setSweepDepth("deep")}
              aria-pressed={sweepDepth === "deep"}
              className={`cursor-pointer rounded border px-2 py-1 text-xs ${
                sweepDepth === "deep" ? "bg-[var(--ink)] text-[var(--bg)] border-[var(--ink)]" : "border-[var(--bd)] text-[var(--mut)]"
              }`}
            >
              Deep + Visual Check
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={loading}
              onClick={onRunAsTextClaim}
              className="cursor-pointer inline-flex items-center gap-1.5 rounded-lg border border-[var(--bd)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--fg)] hover:border-[var(--ink)]"
            >
              <FileText className="h-3.5 w-3.5" />
              Check as claim text instead
            </button>

            {chosen && (
              <button
                type="button"
                disabled={loading}
                onClick={() => onConfirmPerson(chosen.qid, `${chosen.label} (${chosen.qid}) [${sweepDepth}]`)}
                className="cursor-pointer inline-flex items-center gap-1.5 rounded-lg bg-[var(--acc)] px-4 py-1.5 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-50"
              >
                Investigate {chosen.label}
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
