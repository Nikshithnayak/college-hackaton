"use client";

import { useEffect, useState } from "react";
import { fetchHealth } from "@/lib/api";
import type { HealthStatus } from "@/lib/types";

export function BackendHealthBadge() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [offline, setOffline] = useState<boolean>(false);

  useEffect(() => {
    let active = true;
    const poll = () => {
      fetchHealth()
        .then((data) => {
          if (active) {
            setHealth(data);
            setOffline(false);
          }
        })
        .catch(() => {
          if (active) setOffline(true);
        });
    };
    poll();
    const id = setInterval(poll, 15000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);

  if (offline) {
    return (
      <span className="case-sans inline-flex items-center gap-1.5 rounded-full border border-[var(--red)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--red)]">
        <span className="h-2 w-2 rounded-full bg-[var(--red)]" aria-hidden="true" />
        Offline
      </span>
    );
  }

  if (!health) {
    return (
      <span className="case-sans inline-flex items-center gap-1.5 rounded-full border border-[var(--bd)] px-2.5 py-0.5 text-[11px] text-[var(--mut)]">
        Connecting
      </span>
    );
  }

  return (
    <span className="case-sans inline-flex items-center gap-1.5 rounded-full border border-[var(--bd)] bg-[var(--card)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--fg)]">
      <span className="h-2 w-2 rounded-full bg-[var(--grn)]" aria-hidden="true" />
      {health.cuda_available ? "GPU online" : "Online"}
    </span>
  );
}
