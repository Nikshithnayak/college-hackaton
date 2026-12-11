"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Loader2 } from "lucide-react";
import { CaseFileView } from "@/components/CaseFileView";
import { fetchReport } from "@/lib/api";
import type { AnalysisReport } from "@/lib/types";

export default function ReportDetailPage() {
  const params = useParams<{ id: string }>();
  const reportId = params?.id;

  const [report, setReport] = useState<AnalysisReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!reportId) return;
    fetchReport(reportId)
      .then(setReport)
      .catch((err) => setError(err instanceof Error ? err.message : "Case file not found."));
  }, [reportId]);

  if (error) {
    return (
      <div role="alert" className="case-card p-8 text-center space-y-3 my-4">
        <p className="text-base font-semibold text-[var(--red)] m-0">{error}</p>
        <Link href="/cases" className="inline-flex items-center gap-1.5 text-sm text-[var(--acc)] hover:underline">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to Case Library
        </Link>
      </div>
    );
  }

  if (!report) {
    return (
      <div className="case-card p-6 flex items-center gap-2 text-xs text-[var(--mut)]">
        <Loader2 className="h-4 w-4 animate-spin text-[var(--acc)]" />
        Loading Casefile #{reportId}...
      </div>
    );
  }

  return (
    <div className="space-y-4 min-w-0">
      <Link
        href="/cases"
        className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--mut)] hover:text-[var(--fg)]"
      >
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" /> Case Library
      </Link>

      <CaseFileView
        report={report}
        onReportUpdated={setReport}
        onAddClaimContext={() => {
          window.location.href = "/?track=misinformation";
        }}
        onUploadOriginalClick={() => {
          window.location.href = `/compare?case=${report.id}`;
        }}
      />
    </div>
  );
}
