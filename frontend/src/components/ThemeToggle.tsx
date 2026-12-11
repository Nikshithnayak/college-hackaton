"use client";

import { useEffect, useState } from "react";
import { Moon, Sun } from "lucide-react";

export function ThemeToggle() {
  const [theme, setTheme] = useState<"light" | "dark">("light");

  useEffect(() => {
    const saved = window.localStorage.getItem("casefile-theme");
    const initial: "light" | "dark" = saved === "dark" ? "dark" : "light";
    setTheme(initial);
    document.documentElement.setAttribute("data-theme", initial);
  }, []);

  function toggle() {
    const next: "light" | "dark" = theme === "light" ? "dark" : "light";
    setTheme(next);
    window.localStorage.setItem("casefile-theme", next);
    document.documentElement.setAttribute("data-theme", next);
  }

  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={`Switch to ${theme === "light" ? "dark" : "light"} mode`}
      title={`Switch to ${theme === "light" ? "Dark" : "Light"} theme`}
      className="cursor-pointer inline-flex h-8 w-8 items-center justify-center rounded-md border border-[var(--bd)] bg-[var(--card)] text-[var(--fg-sec)] hover:text-[var(--fg)] hover:border-[var(--bd-strong)] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--acc)]"
    >
      {theme === "light" ? (
        <Moon className="h-3.5 w-3.5" aria-hidden="true" />
      ) : (
        <Sun className="h-3.5 w-3.5" aria-hidden="true" />
      )}
    </button>
  );
}
