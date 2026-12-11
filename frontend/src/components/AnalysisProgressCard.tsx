"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AlertCircle, CheckCircle2, Loader2 } from "lucide-react";
import { subscribeJobEvents } from "@/lib/api";
import type { JobStatusResponse } from "@/lib/types";

export function AnalysisProgressCard({
  jobId,
  onClear,
  onCompleted
}: {
  jobId: string;
  onClear: () => void;
  onCompleted?: (reportId: string) => void;
}) {
  const router = useRouter();
  const [job, setJob] = useState<JobStatusResponse>({
    job_id: jobId,
    status: "queued",
    current_step: "Starting checks",
    progress_pct: 5,
    updated_at: ""
  });
  const [streamError, setStreamError] = useState<string | null>(null);

  useEffect(() => {
    const unsub = subscribeJobEvents(
      jobId,
      (latest) => {
        setJob(latest);
        if (latest.status === "completed" && latest.report_id) {
          if (onCompleted) {
            onCompleted(latest.report_id);
          } else {
            router.push(`/report/${latest.report_id}`);
          }
        }
      },
      (msg) => setStreamError(msg)
    );
    return () => unsub();
  }, [jobId, onCompleted, router]);

  const failed = job.status === "failed" || Boolean(streamError);

  return (
    <div
      role={failed ? "alert" : "status"}
      aria-live="polite"
      className="case-card p-4 border-[var(--acc)]"
    >
      <div className="case-sans flex items-start justify-between gap-4">
        <div className="flex items-center gap-2.5">
          {failed ? (
            <AlertCircle className="h-5 w-5 text-[var(--red)] shrink-0" aria-hidden="true" />
          ) : job.status === "completed" ? (
            <CheckCircle2 className="h-5 w-5 text-[var(--grn)] shrink-0" aria-hidden="true" />
          ) : (
            <Loader2 className="h-5 w-5 text-[var(--acc)] animate-spin shrink-0" aria-hidden="true" />
          )}
          <div>
            <div className="text-sm font-semibold text-[var(--fg)]">
              {failed ? "Verification Failed" : "Running Real Forensic Pipeline"}
            </div>
            <div className="text-xs text-[var(--mut)] mt-0.5">
              {streamError || job.error_message || job.current_step}
            </div>
          </div>
        </div>
        <span className="case-mono text-sm font-bold tabular-nums text-[var(--acc)]">
          {job.progress_pct}%
        </span>
      </div>

      <div className="mt-3 h-2 w-full overflow-hidden rounded bg-[var(--bd)]">
        <div
          className={`h-full transition-all duration-300 ${
            failed ? "bg-[var(--red)]" : "bg-[var(--acc)]"
          }`}
          style={{ width: `${Math.max(5, job.progress_pct)}%` }}
        />
      </div>

      {failed && (
        <div className="mt-2.5 flex justify-end">
          <button
            type="button"
            onClick={onClear}
            className="case-sans cursor-pointer text-xs font-medium text-[var(--mut)] hover:text-[var(--fg)] underline"
          >
            Dismiss
          </button>
        </div>
      )}
    </div>
  );
}
