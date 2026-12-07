import type { HTMLAttributes } from "react";
import { cn, humanize, toneFor, type Tone } from "@/lib/utils";

const TONE_CLASSES: Record<Tone, string> = {
  neutral: "bg-secondary text-secondary-foreground border-transparent",
  info: "bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-500/20",
  success: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/20",
  warning: "bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/20",
  danger: "bg-red-500/15 text-red-700 dark:text-red-300 border-red-500/20",
  accent: "bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border-indigo-500/20",
};

export function Badge({ tone = "neutral", className, ...props }: HTMLAttributes<HTMLSpanElement> & { tone?: Tone }) {
  return (
    <span
      className={cn("inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-medium", TONE_CLASSES[tone], className)}
      {...props}
    />
  );
}

export function StatusBadge({ status, className }: { status: string | null | undefined; className?: string }) {
  return (
    <Badge tone={toneFor(status)} className={className} data-status={status ?? ""}>
      {humanize(status)}
    </Badge>
  );
}
