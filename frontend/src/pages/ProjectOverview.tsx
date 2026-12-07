import { Link, useNavigate, useParams } from "react-router-dom";
import { Pause, Play, RotateCcw, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { useActions, useAudit, useProject, useTasks } from "@/hooks/api";
import { useAction } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { ConfirmButton } from "@/components/common/ConfirmButton";
import { Card, CardContent, CardHeader, StatCard } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Notice, Progress } from "@/components/ui/feedback";
import { cn, formatDate, humanize, PROJECT_PHASES, timeAgo } from "@/lib/utils";
import type { Project } from "@/lib/types";

function PhaseTimeline({ project }: { project: Project }) {
  const current = project.phase ? PROJECT_PHASES.indexOf(project.phase as (typeof PROJECT_PHASES)[number]) : -1;
  const done = project.status === "completed";
  return (
    <ol className="flex flex-wrap gap-2">
      {PROJECT_PHASES.map((ph, i) => (
        <li
          key={ph}
          className={cn(
            "rounded-full border px-2.5 py-1 text-xs",
            done || i < current ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
              : i === current ? "border-primary bg-primary/10 font-medium text-primary" : "text-muted-foreground",
          )}
        >
          {humanize(ph)}
        </li>
      ))}
    </ol>
  );
}

export default function ProjectOverviewPage() {
  const { projectId = "" } = useParams();
  const navigate = useNavigate();
  const projectQ = useProject(projectId);
  const tasksQ = useTasks(projectId);
  const actionsQ = useActions({ project_id: projectId, status: "pending" });
  const auditQ = useAudit(projectId);
  const inv = [["project"], ["projects"], ["tasks"], ["dashboard"]];
  const start = useAction(() => api.post(`/api/projects/${projectId}/start`), { invalidate: inv, success: "Requirement analysis started" });
  const pause = useAction(() => api.post(`/api/projects/${projectId}/pause`), { invalidate: inv, success: "Project paused" });
  const resume = useAction(() => api.post(`/api/projects/${projectId}/resume`), { invalidate: inv, success: "Project resumed" });
  const restart = useAction(() => api.post<{ restarted: number }>(`/api/projects/${projectId}/restart-failed`), {
    invalidate: inv, success: (r) => `Restarted ${r.restarted ?? 0} failed task(s)`,
  });
  const del = useAction(() => api.delete(`/api/projects/${projectId}`), { invalidate: [["projects"]], success: "Project deleted", onSuccess: () => navigate("/projects") });

  return (
    <QueryView query={projectQ}>
      {(p) => {
        const stats = p.task_stats;
        const total = Object.values(stats).reduce((a, b) => a + b, 0);
        return (
          <div className="space-y-6">
            <PageHeader
              title={<span className="flex items-center gap-3">{p.name} <StatusBadge status={p.status} /></span>}
              description={p.description || undefined}
              actions={
                <>
                  {p.status === "draft" && <Button onClick={() => start.mutate()} loading={start.isPending}><Play className="h-4 w-4" /> Start analysis</Button>}
                  {p.status !== "paused" && !["draft", "completed", "cancelled"].includes(p.status) && (
                    <Button variant="outline" onClick={() => pause.mutate()} loading={pause.isPending}><Pause className="h-4 w-4" /> Pause</Button>
                  )}
                  {p.status === "paused" && <Button onClick={() => resume.mutate()} loading={resume.isPending}><Play className="h-4 w-4" /> Resume</Button>}
                  {(stats.failed ?? 0) > 0 && <Button variant="outline" onClick={() => restart.mutate()} loading={restart.isPending}><RotateCcw className="h-4 w-4" /> Restart failed</Button>}
                  <ConfirmButton variant="destructive" size="icon" title="Delete project?" description="Removes the project and its history from AgentForge. Workspace files on disk are kept." confirmLabel="Delete" onConfirm={() => del.mutate()} aria-label="Delete project">
                    <Trash2 className="h-4 w-4" />
                  </ConfirmButton>
                </>
              }
            />
            {p.status === "draft" && (
              <Notice>Upload requirement documents on the <Link className="underline" to="requirements">Requirements</Link> page, then start the analysis.</Notice>
            )}
            {p.status === "awaiting_requirements_approval" && (
              <Notice tone="warning">The requirements analysis is waiting for your review. <Link className="font-medium underline" to="requirements">Review requirements</Link></Notice>
            )}
            {p.status === "paused" && <Notice tone="warning">The project is paused. No new tasks will start until you resume it.</Notice>}

            <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
              <StatCard label="Progress" value={`${p.progress}%`} hint={<Progress value={p.progress} className="mt-1" />} />
              <StatCard label="Tasks" value={total} hint={`${stats.completed ?? 0} completed`} />
              <StatCard label="In progress" value={stats.in_progress ?? 0} hint={`${stats.awaiting_review ?? 0} in review`} />
              <StatCard label="Blocked / failed" value={(stats.blocked ?? 0) + (stats.failed ?? 0)} />
              <StatCard label="Pending actions" value={p.pending_actions} hint={<Link to="/actions" className="underline">Open My actions</Link>} />
            </div>

            <Card>
              <CardHeader title="Phases" description={`Current phase: ${humanize(p.phase)}`} />
              <CardContent><PhaseTimeline project={p} /></CardContent>
            </Card>

            <div className="grid gap-6 lg:grid-cols-2">
              <Card>
                <CardHeader title="Waiting for you" actions={<Link to="/actions" className={buttonVariants({ variant: "outline", size: "sm" })}>All actions</Link>} />
                <CardContent className="space-y-2">
                  {actionsQ.data?.length === 0 && <p className="text-sm text-muted-foreground">Nothing needs your attention.</p>}
                  {actionsQ.data?.slice(0, 8).map((a) => (
                    <Link key={a.id} to={`/actions?id=${a.id}`} className="flex items-center justify-between gap-2 rounded border px-3 py-2 text-sm hover:bg-accent/40">
                      <span className="truncate">{a.title}</span>
                      <StatusBadge status={a.priority} />
                    </Link>
                  ))}
                </CardContent>
              </Card>
              <Card>
                <CardHeader title="Recently active tasks" actions={<Link to="tasks" className={buttonVariants({ variant: "outline", size: "sm" })}>Task board</Link>} />
                <CardContent className="space-y-2">
                  {tasksQ.data?.length === 0 && <p className="text-sm text-muted-foreground">No tasks yet.</p>}
                  {[...(tasksQ.data ?? [])].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, 8).map((t) => (
                    <Link key={t.id} to={`tasks?task=${t.id}`} className="flex items-center justify-between gap-2 text-sm hover:underline">
                      <span className="truncate"><span className="font-mono text-xs text-muted-foreground">{t.key}</span> {t.title}</span>
                      <StatusBadge status={t.status} />
                    </Link>
                  ))}
                </CardContent>
              </Card>
            </div>

            <div className="grid gap-6 lg:grid-cols-2">
              <Card>
                <CardHeader title="Configuration" />
                <CardContent className="space-y-1 text-sm">
                  {Object.entries(p.tech_stack).filter(([, v]) => v).map(([k, v]) => (
                    <div key={k} className="flex justify-between"><span className="text-muted-foreground">{humanize(k)}</span><span>{v}</span></div>
                  ))}
                  <div className="flex justify-between gap-4"><span className="text-muted-foreground">Workspace</span><span className="truncate font-mono text-xs" title={p.workspace_path}>{p.workspace_path}</span></div>
                  <div className="flex justify-between"><span className="text-muted-foreground">Created</span><span>{formatDate(p.created_at)}</span></div>
                  {p.completed_at && <div className="flex justify-between"><span className="text-muted-foreground">Completed</span><span>{formatDate(p.completed_at)}</span></div>}
                  <details className="pt-2">
                    <summary className="cursor-pointer text-muted-foreground">Execution settings</summary>
                    <div className="mt-2 grid grid-cols-2 gap-1 text-xs">
                      {Object.entries(p.settings).filter(([k]) => k !== "status_before_pause").map(([k, v]) => (
                        <div key={k} className="contents"><span className="text-muted-foreground">{humanize(k)}</span><span className="break-words">{Array.isArray(v) ? v.join(", ") : String(v)}</span></div>
                      ))}
                    </div>
                  </details>
                </CardContent>
              </Card>
              <Card>
                <CardHeader title="Activity" description="Audit trail: who or what did what" />
                <CardContent className="max-h-80 space-y-1.5 overflow-y-auto">
                  {auditQ.data?.slice(0, 40).map((a) => (
                    <div key={a.id} className="flex justify-between gap-2 text-sm">
                      <span className="truncate"><span className="font-medium">{humanize(a.action)}</span> <span className="text-muted-foreground">by {a.actor_type}{a.actor_id ? `:${a.actor_id}` : ""}</span></span>
                      <span className="shrink-0 text-xs text-muted-foreground">{timeAgo(a.created_at)}</span>
                    </div>
                  ))}
                </CardContent>
              </Card>
            </div>
          </div>
        );
      }}
    </QueryView>
  );
}
