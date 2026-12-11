"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Lock, Menu, Search, X } from "lucide-react";
import { fetchHealth } from "@/lib/api";
import { HeaderNav, type UtilityModalType, WORKSPACE_NAV_ITEMS } from "./HeaderNav";
import { SystemStatusPopover } from "./SystemStatusPopover";
import { ThemeToggle } from "./ThemeToggle";
import { ThreatAlertsBadge } from "./ThreatAlertsBadge";
import { BrandMark } from "./ui/WorkbenchPrimitives";
import { UtilityModals } from "./UtilityModals";

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/";
  const router = useRouter();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [quickJump, setQuickJump] = useState("");
  const [utilityModal, setUtilityModal] = useState<UtilityModalType>(null);
  const [ledgerCount, setLedgerCount] = useState<number | null>(null);
  const [ledgerValid, setLedgerValid] = useState<boolean>(true);
  const searchInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    fetchHealth()
      .then((h) => {
        setLedgerCount(h.ledger_entries ?? null);
        setLedgerValid(h.ledger_valid !== false);
      })
      .catch(() => {});
  }, [pathname]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        searchInputRef.current?.focus();
      }
      if (e.key === "Escape" && drawerOpen) {
        setDrawerOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  const activeNav =
    WORKSPACE_NAV_ITEMS.find((item) => item.match(pathname)) || WORKSPACE_NAV_ITEMS[0];

  function handleQuickSearch(e: React.FormEvent) {
    e.preventDefault();
    const q = quickJump.trim();
    if (!q) return;
    setQuickJump("");
    router.push(`/cases?q=${encodeURIComponent(q)}`);
  }

  return (
    <div className="min-h-screen w-full lg:flex overflow-x-clip bg-[var(--bg)] text-[var(--fg)]">
      {/* Desktop Fixed Minimal Sidebar */}
      <aside className="hidden lg:flex lg:w-[216px] lg:flex-col lg:fixed lg:inset-y-0 border-r border-[var(--bd)] bg-[var(--rail)] z-30">
        <div className="h-12 px-3.5 flex items-center justify-between border-b border-[var(--bd)] shrink-0">
          <Link
            href="/"
            className="flex items-center gap-2 text-[var(--fg)] font-semibold text-sm tracking-tight focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--acc)] rounded"
          >
            <BrandMark className="h-4.5 w-4.5 shrink-0" />
            <span>Casefile</span>
          </Link>
        </div>

        <div className="flex-1 overflow-y-auto px-2.5 py-3">
          <HeaderNav onOpenUtility={(p) => setUtilityModal(p)} />
        </div>

        <div className="p-2.5 border-t border-[var(--bd)]">
          <button
            type="button"
            onClick={() => setUtilityModal("about")}
            className="w-full cursor-pointer flex items-center justify-between rounded-md px-2 py-1.5 text-[11px] text-[var(--mut)] hover:text-[var(--fg)] hover:bg-[var(--card)] transition-colors"
          >
            <span className="inline-flex items-center gap-1.5">
              <Lock
                className={`h-3 w-3 ${ledgerValid ? "text-[var(--grn)]" : "text-[var(--red)]"}`}
                aria-hidden="true"
              />
              Ledger
            </span>
            <span className="case-mono tabular-nums">
              {ledgerCount !== null ? `${ledgerCount} sealed` : "SHA-256"}
            </span>
          </button>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-black/40"
            onClick={() => setDrawerOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative w-64 max-w-[82vw] bg-[var(--rail)] border-r border-[var(--bd)] flex flex-col h-full z-10">
            <div className="h-12 px-3.5 flex items-center justify-between border-b border-[var(--bd)]">
              <Link
                href="/"
                onClick={() => setDrawerOpen(false)}
                className="flex items-center gap-2 text-[var(--fg)] font-semibold text-sm"
              >
                <BrandMark className="h-4.5 w-4.5" />
                Casefile
              </Link>
              <button
                type="button"
                onClick={() => setDrawerOpen(false)}
                aria-label="Close navigation menu"
                className="cursor-pointer rounded-md border border-[var(--bd)] bg-[var(--card)] p-1 text-[var(--fg)]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-2.5">
              <HeaderNav
                onNavigate={() => setDrawerOpen(false)}
                onOpenUtility={(p) => setUtilityModal(p)}
              />
            </div>
          </aside>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0 lg:pl-[216px]">
        <header className="sticky top-0 z-40 h-12 border-b border-[var(--bd)] bg-[var(--bg)]/95 backdrop-blur-sm">
          <div className="h-full max-w-[1200px] mx-auto px-4 sm:px-6 flex items-center justify-between gap-3 min-w-0">
            <div className="flex items-center gap-2.5 min-w-0 flex-1">
              <button
                type="button"
                onClick={() => setDrawerOpen(true)}
                aria-label="Open workspace navigation"
                className="lg:hidden cursor-pointer inline-flex items-center justify-center rounded-md border border-[var(--bd)] bg-[var(--card)] p-1.5 text-[var(--fg)] shrink-0"
              >
                <Menu className="h-4 w-4" />
              </button>

              <Link
                href="/"
                className="lg:hidden flex items-center gap-1.5 font-semibold text-sm text-[var(--fg)] shrink-0"
              >
                <BrandMark className="h-4 w-4" />
                <span>Casefile</span>
              </Link>

              <span className="hidden lg:inline text-xs font-medium text-[var(--mut)] mr-2 shrink-0">
                {activeNav.label}
              </span>

              <form onSubmit={handleQuickSearch} className="hidden sm:flex items-center relative w-full max-w-[340px]">
                <Search className="h-3.5 w-3.5 text-[var(--mut)] absolute left-2.5 pointer-events-none" aria-hidden="true" />
                <input
                  ref={searchInputRef}
                  id="workspace-search"
                  name="workspaceSearch"
                  type="search"
                  value={quickJump}
                  onChange={(e) => setQuickJump(e.target.value)}
                  placeholder="Search cases, URLs, SHA-256..."
                  aria-label="Search cases, URLs, or hashes"
                  className="w-full h-8 rounded-md border border-[var(--bd)] bg-[var(--card)] pl-8 pr-14 text-xs text-[var(--fg)] placeholder:text-[var(--mut)] focus:border-[var(--acc)] focus:outline-none transition-colors"
                />
                <span className="hidden md:inline-flex items-center gap-0.5 absolute right-2 pointer-events-none">
                  <kbd className="case-mono rounded border border-[var(--bd)] bg-[var(--sub)] px-1 py-0.2 text-[10px] text-[var(--mut)]">
                    Ctrl
                  </kbd>
                  <kbd className="case-mono rounded border border-[var(--bd)] bg-[var(--sub)] px-1 py-0.2 text-[10px] text-[var(--mut)]">
                    K
                  </kbd>
                </span>
              </form>
            </div>

            <div className="flex items-center gap-1.5 shrink-0">
              <ThreatAlertsBadge />
              <SystemStatusPopover />
              <ThemeToggle />
            </div>
          </div>
        </header>

        <main className="flex-1 w-full max-w-[1200px] mx-auto px-4 sm:px-6 py-6 min-w-0">
          {children}
        </main>
      </div>

      <UtilityModals activeModal={utilityModal} onClose={() => setUtilityModal(null)} />
    </div>
  );
}
