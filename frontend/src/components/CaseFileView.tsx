"use client";

import type { AnalysisReport } from "@/lib/types";
import { TabbedCasefileReport } from "./redesign/TabbedCasefileReport";

export function CaseFileView({
  report,
  onReportUpdated,
  onAddClaimContext,
  onUploadOriginalClick
}: {
  report: AnalysisReport;
  compactHeader?: boolean;
  onReportUpdated?: (updated: AnalysisReport) => void;
  onAddClaimContext?: () => void;
  onUploadOriginalClick?: () => void;
}) {
  return (
    <TabbedCasefileReport
      report={report}
      onReportUpdated={onReportUpdated}
      onAddClaimContext={onAddClaimContext}
      onUploadOriginalClick={onUploadOriginalClick}
    />
  );
}
