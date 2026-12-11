"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, Chrome, Cpu, Lock, RefreshCw, X } from "lucide-react";
import { fetchCorpusStats, fetchHealth, verifyLedgerIntegrity } from "@/lib/api";
import type { CorpusStats, HealthStatus } from "@/lib/types";
import type { UtilityModalType } from "./HeaderNav";

export function UtilityModals({
  activeModal,
  onClose
}: {
  activeModal: UtilityModalType;
  onClose: () => void;
}) {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [stats, setStats] = useState<CorpusStats | null>(null);
  const [ledgerCheck, setLedgerCheck] = useState<{
    valid?: boolean;
    checked_entries?: number;
    error?: string;
  } | null>(null);
  const [checkingLedger, setCheckingLedger] = useState(false);

  useEffect(() => {
    if (!activeModal) return;
    fetchHealth().then(setHealth).catch(() => {});
    fetchCorpusStats().then(setStats).catch(() => {});
  }, [activeModal]);

  useEffect(() => {
    if (!activeModal) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [activeModal, onClose]);

  if (!activeModal) return null;

  const handleVerifyLedger = async () => {
    setCheckingLedger(true);
    try {
      const res = await verifyLedgerIntegrity();
      setLedgerCheck(res);
    } catch {
      setLedgerCheck({ error: "Could not reach ledger endpoint" });
    } finally {
      setCheckingLedger(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40">
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Workspace utility dialog"
        className="case-card w-full max-w-md p-5 space-y-4 border border-[var(--bd-strong)] shadow-sm"
      >
        <div className="flex items-start justify-between gap-3 border-b border-[var(--bd)] pb-3">
          <h2 className="text-base font-semibold text-[var(--fg)] m-0">
            {activeModal === "settings"
              ? "Settings"
              : activeModal === "help"
              ? "Chrome Extension & Documentation"
              : "Audit Ledger"}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="cursor-pointer rounded-md border border-[var(--bd)] bg-[var(--sub)] p-1 text-[var(--mut)] hover:text-[var(--fg)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {activeModal === "settings" && (
          <div className="space-y-3 text-xs">
            <div className="case-panel p-3 flex items-center justify-between gap-3">
              <div>
                <div className="font-medium text-[var(--fg)]">Appearance</div>
                <div className="text-[var(--mut)] mt-0.5">Toggle Light or Dark surface mode</div>
              </div>
              <button
                type="button"
                onClick={() => {
                  const cur = document.documentElement.getAttribute("data-theme") || "light";
                  const next = cur === "light" ? "dark" : "light";
                  window.localStorage.setItem("casefile-theme", next);
                  document.documentElement.setAttribute("data-theme", next);
                }}
                className="cursor-pointer rounded-md border border-[var(--bd-strong)] bg-[var(--card)] px-2.5 py-1.5 font-medium text-[var(--fg)] hover:bg-[var(--sub)]"
              >
                Toggle theme
              </button>
            </div>

            <div className="case-panel p-3 space-y-2">
              <div className="font-medium text-[var(--fg)] flex items-center gap-1.5">
                <Cpu className="h-3.5 w-3.5 text-[var(--mut)]" />
                Runtime status
              </div>
              <div className="grid grid-cols-2 gap-2 text-[11px]">
                <div className="rounded border border-[var(--bd)] bg-[var(--card)] p-2">
                  <div className="text-[var(--mut)]">Device</div>
                  <div className="case-mono font-medium text-[var(--fg)] mt-0.5">
                    {health?.cuda_available ? health.gpu_name || "GPU" : "CPU"}
                  </div>
                </div>
                <div className="rounded border border-[var(--bd)] bg-[var(--card)] p-2">
                  <div className="text-[var(--mut)]">Stored reports</div>
                  <div className="case-mono font-medium text-[var(--fg)] mt-0.5">
                    {stats?.total_reports ?? health?.recent_reports_count ?? 0}
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}

        {activeModal === "help" && (
          <div className="space-y-3 text-xs text-[var(--fg-sec)] leading-relaxed">
            <div className="case-panel p-3 space-y-2">
              <div className="font-medium text-[var(--fg)] flex items-center gap-1.5">
                <Chrome className="h-3.5 w-3.5 text-[var(--mut)]" />
                Browser extension (Manifest V3)
              </div>
              <ol className="space-y-1 pl-4 m-0 list-decimal text-[var(--mut)]">
                <li>
                  Open <code className="case-mono text-[var(--fg)]">chrome://extensions</code> and enable Developer mode.
                </li>
                <li>
                  Click <strong>Load unpacked</strong> and select{" "}
                  <code className="case-mono text-[var(--fg)]">d:\ceaton\extension</code>.
                </li>
                <li>Right-click any image or open the popup on an article to inspect it locally.</li>
              </ol>
            </div>
            <div className="case-panel p-3 space-y-1">
              <div className="font-medium text-[var(--fg)]">Dual-axis scoring</div>
              <p className="m-0 text-[var(--mut)]">
                Media Authenticity evaluates C2PA provenance, ELA/FFT artifacts, frame deepfakes, and audio synthesis
                independently from Claim Veracity (fact-check archives and news grounding).
              </p>
            </div>
          </div>
        )}

        {activeModal === "about" && (
          <div className="space-y-3 text-xs text-[var(--fg-sec)] leading-relaxed">
            <p className="m-0 text-[var(--mut)]">
              Every completed dossier appends a deterministic SHA-256 chain record linking input hashes and verdicts.
            </p>
            <div className="case-panel p-3 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 font-medium text-[var(--fg)]">
                  <Lock className="h-3.5 w-3.5 text-[var(--grn)]" />
                  Chain verification
                </span>
                <button
                  type="button"
                  onClick={handleVerifyLedger}
                  disabled={checkingLedger}
                  className="cursor-pointer inline-flex items-center gap-1 rounded border border-[var(--bd-strong)] bg-[var(--card)] px-2.5 py-1 text-[11px] font-medium hover:bg-[var(--sub)]"
                >
                  <RefreshCw className={`h-3 w-3 ${checkingLedger ? "animate-spin" : ""}`} />
                  {checkingLedger ? "Verifying..." : "Verify SHA-256"}
                </button>
              </div>
              {ledgerCheck && (
                <div className="flex items-center gap-2 text-[11px] case-mono">
                  <CheckCircle2
                    className={`h-3.5 w-3.5 ${ledgerCheck.valid ? "text-[var(--grn)]" : "text-[var(--red)]"}`}
                  />
                  <span>
                    {ledgerCheck.error
                      ? ledgerCheck.error
                      : `${ledgerCheck.valid ? "VALID" : "MISMATCH"} · ${ledgerCheck.checked_entries ?? 0} entries`}
                  </span>
                </div>
              )}
            </div>
          </div>
        )}

        <div className="flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="case-btn-primary cursor-pointer rounded-md px-3.5 py-1.5 text-xs font-medium"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
