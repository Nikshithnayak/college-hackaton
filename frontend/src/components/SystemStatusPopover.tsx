"use client";

import { useEffect, useState } from "react";
import { Activity, CheckCircle2, Cpu, Info, RefreshCw, Shield } from "lucide-react";
import { fetchHealth, fetchScraperDoctor } from "@/lib/api";
import type { HealthStatus, ScraperDoctorReport } from "@/lib/types";

export function SystemStatusPopover() {
  const [open, setOpen] = useState(false);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [doctor, setDoctor] = useState<ScraperDoctorReport | null>(null);
  const [offline, setOffline] = useState(false);
  const [probing, setProbing] = useState(false);

  const loadHealth = async () => {
    try {
      const h = await fetchHealth();
      setHealth(h);
      setOffline(false);
    } catch {
      setOffline(true);
    }
  };

  const loadDoctor = async (live = false) => {
    if (live) setProbing(true);
    try {
      const d = await fetchScraperDoctor(live);
      setDoctor(d);
    } catch {
      // optional
    } finally {
      if (live) setProbing(false);
    }
  };

  useEffect(() => {
    loadHealth();
    const id = setInterval(loadHealth, 25000);
    return () => clearInterval(id);
  }, []);

  const ledgerBroken = health?.ledger_valid === false;
  const dotCls = offline || ledgerBroken ? "bg-[var(--red)]" : health ? "bg-[var(--grn)]" : "bg-[var(--mut)]";
  const statusLabel = offline
    ? "Offline"
    : ledgerBroken
    ? "Ledger Alert"
    : !health
    ? "Connecting"
    : "Ready";

  const readyChannels =
    doctor?.channels?.filter((c) => c.status === "ready" || c.status === "public_fallback").length ?? 0;

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => {
          const next = !open;
          setOpen(next);
          if (next) {
            loadHealth();
            if (!doctor) loadDoctor(false);
          }
        }}
        aria-expanded={open}
        aria-label="System engine telemetry"
        className="cursor-pointer inline-flex h-8 items-center gap-1.5 rounded-md border border-[var(--bd)] bg-[var(--card)] px-2.5 text-xs font-medium text-[var(--fg-sec)] hover:text-[var(--fg)] hover:border-[var(--bd-strong)] transition-colors"
      >
        <span className={`h-2 w-2 rounded-full shrink-0 ${dotCls}`} aria-hidden="true" />
        <span className="hidden sm:inline whitespace-nowrap">{statusLabel}</span>
      </button>

      {open && (
        <div className="case-card absolute right-0 mt-1.5 w-80 p-3.5 shadow-sm z-50 space-y-3 text-xs">
          <div className="flex items-center justify-between border-b border-[var(--bd)] pb-2">
            <span className="font-medium text-[var(--fg)] flex items-center gap-1.5">
              <Activity className="h-3.5 w-3.5 text-[var(--mut)]" aria-hidden="true" />
              System status
            </span>
            <button
              type="button"
              onClick={() => {
                loadHealth();
                loadDoctor(true);
              }}
              disabled={probing}
              className="cursor-pointer inline-flex items-center gap-1 rounded border border-[var(--bd)] px-2 py-0.5 text-[11px] font-medium hover:border-[var(--bd-strong)]"
            >
              <RefreshCw className={`h-3 w-3 ${probing ? "animate-spin" : ""}`} />
              {probing ? "Checking" : "Recheck"}
            </button>
          </div>

          {offline ? (
            <div className="rounded border border-[var(--red)]/40 bg-[var(--red-soft)] p-2 text-[var(--red)]">
              FastAPI backend service on port 8000 is unreachable.
            </div>
          ) : health ? (
            <div className="space-y-2.5">
              <div className="grid grid-cols-2 gap-2">
                <div className="case-panel p-2">
                  <div className="text-[10px] text-[var(--mut)]">Compute</div>
                  <div className="font-medium text-[var(--fg)] flex items-center gap-1 mt-0.5 truncate">
                    <Cpu className="h-3 w-3 text-[var(--mut)] shrink-0" />
                    {health.cuda_available ? health.gpu_name || "GPU" : "CPU"}
                  </div>
                </div>
                <div className="case-panel p-2">
                  <div className="text-[10px] text-[var(--mut)]">Audit ledger</div>
                  <div className="font-medium text-[var(--fg)] flex items-center gap-1 mt-0.5">
                    <Shield className="h-3 w-3 text-[var(--grn)] shrink-0" />
                    {health.ledger_valid !== false ? `${health.ledger_entries ?? 0} sealed` : "Check"}
                  </div>
                </div>
              </div>

              <div className="space-y-1">
                <div className="flex items-center justify-between">
                  <span className="text-[var(--mut)]">C2PA / ELA / FFT</span>
                  <span className="inline-flex items-center gap-1 text-[var(--fg)] font-medium">
                    <CheckCircle2 className="h-3 w-3 text-[var(--grn)]" />
                    {health.c2pa_available ? "Active" : "Partial"}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-[var(--mut)]">Video decomposition</span>
                  <span className="inline-flex items-center gap-1 text-[var(--fg)] font-medium">
                    <CheckCircle2 className="h-3 w-3 text-[var(--grn)]" />
                    {health.ffmpeg_available ? "FFmpeg" : "Image"}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-[var(--mut)]">LLM synthesis</span>
                  <span className="inline-flex items-center gap-1 text-[var(--fg)] font-medium">
                    {health.gemini_configured && !health.gemini_key_invalid ? (
                      <>
                        <CheckCircle2 className="h-3 w-3 text-[var(--grn)]" /> Connected
                      </>
                    ) : (
                      <>
                        <Info className="h-3 w-3 text-[var(--amb)]" /> Deterministic
                      </>
                    )}
                  </span>
                </div>
              </div>

              {doctor && doctor.channels && (
                <div className="border-t border-[var(--bd)] pt-2 space-y-1">
                  <div className="text-[11px] font-medium text-[var(--mut)]">
                    OSINT channels ({readyChannels}/{doctor.channels.length})
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {doctor.channels.map((ch) => {
                      const ok = ch.status === "ready" || ch.status === "public_fallback";
                      return (
                        <span
                          key={ch.channel}
                          title={ch.detail}
                          className={`rounded px-1.5 py-0.5 text-[10px] border ${
                            ok
                              ? "border-[var(--bd)] bg-[var(--sub)] text-[var(--fg)]"
                              : "border-[var(--bd)] bg-[var(--bg)] text-[var(--mut)]"
                          }`}
                        >
                          {ch.label}
                        </span>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="text-[var(--mut)] py-2">Connecting...</div>
          )}
        </div>
      )}
    </div>
  );
}
