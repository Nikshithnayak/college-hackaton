"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Bell, Check, ExternalLink } from "lucide-react";
import { ackThreatAlert, fetchThreatAlerts } from "@/lib/api";
import type { ThreatAlertItem } from "@/lib/types";

export function ThreatAlertsBadge() {
  const [alerts, setAlerts] = useState<ThreatAlertItem[]>([]);
  const [open, setOpen] = useState(false);

  const loadAlerts = async () => {
    try {
      const rows = await fetchThreatAlerts(true);
      setAlerts(rows);
    } catch {
      // ignore offline
    }
  };

  useEffect(() => {
    loadAlerts();
    const t = setInterval(loadAlerts, 30000);
    return () => clearInterval(t);
  }, []);

  const handleAck = async (id: string) => {
    try {
      await ackThreatAlert(id);
      setAlerts((prev) => prev.filter((a) => a.id !== id));
    } catch {
      // ignore
    }
  };

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => {
          setOpen((v) => !v);
          loadAlerts();
        }}
        aria-label={`Watchlist alerts (${alerts.length} unread)`}
        className="cursor-pointer relative inline-flex h-8 w-8 items-center justify-center rounded-md border border-[var(--bd)] bg-[var(--card)] text-[var(--mut)] hover:text-[var(--fg)] hover:border-[var(--bd-strong)] transition-colors"
      >
        <Bell className="h-3.5 w-3.5" aria-hidden="true" />
        {alerts.length > 0 && (
          <span className="case-mono -top-1 -right-1 absolute flex h-4 min-w-4 items-center justify-center rounded-full bg-[var(--red)] px-1 text-[10px] font-semibold text-white">
            {alerts.length > 9 ? "9+" : alerts.length}
          </span>
        )}
      </button>

      {open && (
        <div className="case-card absolute right-0 mt-1.5 w-80 p-3 shadow-sm z-50 space-y-2.5">
          <div className="flex items-center justify-between border-b border-[var(--bd)] pb-1.5">
            <span className="text-xs font-medium text-[var(--fg)]">Watchlist alerts</span>
            <Link
              href="/radar?tab=watchlists"
              onClick={() => setOpen(false)}
              className="text-[11px] font-medium text-[var(--acc)] hover:underline"
            >
              Manage monitors
            </Link>
          </div>

          {alerts.length === 0 ? (
            <p className="m-0 text-xs text-[var(--mut)] py-2">No unread alerts.</p>
          ) : (
            <div className="max-h-72 overflow-y-auto space-y-2">
              {alerts.slice(0, 8).map((al) => (
                <div
                  key={al.id}
                  className="rounded-md border border-[var(--bd)] bg-[var(--sub)] p-2.5 text-xs space-y-1"
                >
                  <div className="flex items-start justify-between gap-2">
                    <span
                      className={`font-medium ${
                        al.severity === "high" ? "text-[var(--red)]" : "text-[var(--amb)]"
                      }`}
                    >
                      {al.title}
                    </span>
                    <button
                      type="button"
                      onClick={() => handleAck(al.id)}
                      title="Acknowledge"
                      className="cursor-pointer rounded border border-[var(--bd)] bg-[var(--card)] px-1.5 py-0.5 text-[10px] text-[var(--mut)] hover:text-[var(--fg)]"
                    >
                      <Check className="h-3 w-3" />
                    </button>
                  </div>
                  <p className="m-0 text-[11px] text-[var(--mut)] leading-snug">{al.summary}</p>
                  {al.evidence_url && (
                    <a
                      href={al.evidence_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-[11px] text-[var(--acc)] hover:underline"
                    >
                      Source <ExternalLink className="h-3 w-3" />
                    </a>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
