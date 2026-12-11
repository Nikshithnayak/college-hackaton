"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BookOpen,
  Chrome,
  FileSearch,
  FolderArchive,
  GitCompare,
  Radio,
  Settings,
  ShieldAlert,
  UserCheck
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  match: (p: string) => boolean;
}

export const WORKSPACE_NAV_ITEMS: NavItem[] = [
  {
    href: "/",
    label: "Investigate",
    icon: FileSearch,
    match: (p) => p === "/"
  },
  {
    href: "/cases",
    label: "Cases",
    icon: FolderArchive,
    match: (p) => p.startsWith("/cases") || p.startsWith("/report")
  },
  {
    href: "/compare",
    label: "Compare",
    icon: GitCompare,
    match: (p) => p.startsWith("/compare")
  },
  {
    href: "/radar",
    label: "Radar",
    icon: Radio,
    match: (p) => p.startsWith("/radar")
  },
  {
    href: "/investigate",
    label: "Entities",
    icon: UserCheck,
    match: (p) => p.startsWith("/investigate")
  },
  {
    href: "/hunt",
    label: "Threat Hunt",
    icon: ShieldAlert,
    match: (p) => p.startsWith("/hunt")
  }
];

export type UtilityModalType = "settings" | "help" | "about" | null;

export function HeaderNav({
  onNavigate,
  onOpenUtility
}: {
  onNavigate?: () => void;
  onOpenUtility?: (panel: UtilityModalType) => void;
}) {
  const pathname = usePathname() || "/";

  const utilityItems: Array<{
    key: Exclude<UtilityModalType, null>;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
  }> = [
    { key: "help", label: "Extension & docs", icon: Chrome },
    { key: "settings", label: "Settings", icon: Settings },
    { key: "about", label: "Audit ledger", icon: BookOpen }
  ];

  return (
    <nav aria-label="Workspace navigation" className="space-y-5">
      <div className="space-y-0.5">
        {WORKSPACE_NAV_ITEMS.map((item) => {
          const active = item.match(pathname);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={`flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] transition-colors ${
                active
                  ? "bg-[var(--card)] text-[var(--fg)] font-medium border border-[var(--bd)]"
                  : "text-[var(--mut)] hover:text-[var(--fg)] hover:bg-[var(--card)]/60 border border-transparent font-normal"
              }`}
            >
              <Icon
                className={`h-4 w-4 shrink-0 ${
                  active ? "text-[var(--fg)]" : "text-[var(--mut)]"
                }`}
                aria-hidden="true"
              />
              <span className="truncate">{item.label}</span>
            </Link>
          );
        })}
      </div>

      <div className="border-t border-[var(--bd)] pt-3 space-y-0.5">
        {utilityItems.map((u) => {
          const Icon = u.icon;
          return (
            <button
              key={u.key}
              type="button"
              onClick={() => {
                onNavigate?.();
                onOpenUtility?.(u.key);
              }}
              className="w-full cursor-pointer flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] font-normal text-[var(--mut)] hover:text-[var(--fg)] hover:bg-[var(--card)]/60 transition-colors text-left"
            >
              <Icon className="h-4 w-4 shrink-0 text-[var(--mut)]" aria-hidden="true" />
              <span className="truncate">{u.label}</span>
            </button>
          );
        })}
      </div>
    </nav>
  );
}
