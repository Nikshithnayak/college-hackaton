import type { VerdictLabel } from "@/lib/types";

export function getToneColorClass(tone?: "red" | "amb" | "grn" | "gry") {
  switch (tone) {
    case "red":
      return "text-[var(--red)]";
    case "grn":
      return "text-[var(--grn)]";
    case "gry":
      return "text-[var(--mut)]";
    default:
      return "text-[var(--amb)]";
  }
}

export function getVerdictStyle(label: VerdictLabel) {
  switch (label) {
    case "Verified Authentic":
      return {
        toneClass: "text-[var(--grn)] border-[var(--grn)]",
        badge: "border-[var(--grn)] text-[var(--grn)] bg-transparent"
      };
    case "Synthetic / Deepfake":
    case "Compound Misinformation":
      return {
        toneClass: "text-[var(--red)] border-[var(--red)]",
        badge: "border-[var(--red)] text-[var(--red)] bg-transparent"
      };
    case "Out-of-Context / Cheapfake":
      return {
        toneClass: "text-[var(--amb)] border-[var(--amb)]",
        badge: "border-[var(--amb)] text-[var(--amb)] bg-transparent"
      };
    default:
      return {
        toneClass: "text-[var(--amb)] border-[var(--amb)]",
        badge: "border-[var(--mut)] text-[var(--mut)] bg-transparent"
      };
  }
}

export function VerdictBadge({ label }: { label: VerdictLabel }) {
  const style = getVerdictStyle(label);
  return (
    <span
      className={`case-sans inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-wide ${style.badge}`}
    >
      {label}
    </span>
  );
}

export function CalibrationBar({
  label,
  value
}: {
  label: string;
  value: number;
}) {
  const clamped = Math.max(0, Math.min(100, Math.round(value)));
  return (
    <div className="my-2.5">
      <div className="case-sans flex justify-between text-[13px] mb-1">
        <span className="text-[var(--fg)]">{label}</span>
        <span className="case-mono font-semibold tabular-nums text-[var(--fg)]">
          {clamped}%
        </span>
      </div>
      <div className="h-2 w-full overflow-hidden rounded bg-[var(--bd)]">
        <div
          className="h-full bg-[var(--acc)] transition-all duration-300"
          style={{ width: `${clamped}%` }}
        />
      </div>
    </div>
  );
}
