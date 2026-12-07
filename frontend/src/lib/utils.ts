import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

export function formatDate(value: string | null | undefined, withTime = true): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return withTime ? d.toLocaleString() : d.toLocaleDateString();
}

export function timeAgo(value: string | null | undefined): string {
  if (!value) return "—";
  const diff = (Date.now() - new Date(value).getTime()) / 1000;
  if (diff < 60) return `${Math.max(0, Math.floor(diff))}s ago`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

export function humanize(value: string | null | undefined): string {
  if (!value) return "—";
  return value.replace(/[_.-]+/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

export function formatNumber(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return new Intl.NumberFormat().format(n);
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function formatCost(n: number | null | undefined): string {
  if (n === null || n === undefined) return "n/a";
  return `$${n.toFixed(n < 1 ? 4 : 2)}`;
}

export type Tone = "neutral" | "info" | "success" | "warning" | "danger" | "accent";

const TONES: Record<string, Tone> = {
  // generic
  completed: "success", passed: "success", succeeded: "success", approved: "success", available: "success", accepted: "success", ok: "success",
  in_progress: "info", running: "info", analyzing: "info", planning: "info", deploying: "info", pending: "warning", queued: "neutral",
  ready: "accent", backlog: "neutral", draft: "neutral", skipped: "neutral", unknown: "neutral", superseded: "neutral", cancelled: "neutral",
  awaiting_review: "warning", awaiting_human: "warning", awaiting_approval: "warning", pending_approval: "warning",
  awaiting_requirements_approval: "warning", awaiting_deployment_approval: "warning", changes_requested: "warning", paused: "warning",
  blocked: "danger", failed: "danger", error: "danger", rejected: "danger", unavailable: "danger", timed_out: "danger",
  // severities
  critical: "danger", high: "danger", medium: "warning", low: "info", info: "neutral",
};

export function toneFor(status: string | null | undefined): Tone {
  return (status && TONES[status]) || "neutral";
}

export const TASK_STATUSES = [
  "backlog", "ready", "in_progress", "awaiting_review", "changes_requested", "awaiting_human", "blocked", "completed", "failed", "cancelled",
] as const;

export const PRIORITIES = ["critical", "high", "medium", "low"] as const;

export const TASK_TYPES = [
  "requirement_analysis", "planning", "architecture", "database", "backend", "frontend", "integration", "testing",
  "code_review", "security_review", "deployment", "documentation", "business_analysis", "consultation", "fix", "human", "other",
] as const;

export const MESSAGE_TYPES = [
  "information", "question", "decision", "task_assignment", "review_feedback", "blocker", "escalation", "approval_request",
] as const;

export const PROJECT_PHASES = [
  "requirement_analysis", "architecture_design", "database_design", "backend_development", "frontend_development",
  "integration", "testing", "code_review", "security_review", "deployment_preparation", "documentation",
] as const;

export const REVIEW_STAGES = [
  "syntax_validation", "build_validation", "unit_test_validation", "integration_test_validation",
  "code_quality_review", "security_review", "architecture_compliance", "acceptance_criteria_validation",
] as const;

/** Action types whose response is an approve/reject decision. */
export const APPROVAL_ACTION_TYPES = new Set([
  "approval", "requirements_approval", "requirement_change_approval", "architecture_approval", "file_overwrite",
  "command_approval", "deployment_approval",
]);
