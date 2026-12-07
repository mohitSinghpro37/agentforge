import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Bot, CheckCircle2, Coins, FolderGit2, Inbox, ListTodo, Plus } from "lucide-react";
import { useDashboard } from "@/hooks/api";
import { QueryView } from "@/components/common/QueryView";
import { PageHeader } from "@/components/common/PageHeader";
import { Card, CardContent, CardHeader, StatCard } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { EmptyState, Progress, Skeleton } from "@/components/ui/feedback";
import { formatCost, formatNumber, humanize, timeAgo, TASK_STATUSES } from "@/lib/utils";
import { useAppStore } from "@/store/app";

const STATUS_COLORS: Record<string, string> = {
  backlog: "#94a3b8", ready: "#6366f1", in_progress: "#0ea5e9", awaiting_review: "#f59e0b", changes_requested: "#fb923c",
  awaiting_human: "#eab308", blocked: "#ef4444", completed: "#10b981", failed: "#b91c1c", cancelled: "#cbd5e1",
};

function LiveFeed() {
  const events = useAppStore((s) => s.events);
  return (
    <Card>
      <CardHeader title="Live activity" description="Real-time events from agents and workflows" />
      <CardContent className="max-h-80 space-y-2 overflow-y-auto">
        {events.length === 0 && <p className="text-sm text-muted-foreground">No events since this page was opened.</p>}
        {events.slice(0, 40).map((e, i) => (
          <div key={i} className="flex items-start gap-2 text-sm">
            <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-primary" />
            <div className="min-w-0 flex-1">
              <span className="font-medium">{humanize(e.type)}</span>{" "}
              <span className="text-muted-foreground">
                {String(e.data.title ?? e.data.message ?? e.data.status ?? e.data.path ?? e.data.agent_name ?? "")}
              </span>
            </div>
            <span className="shrink-0 text-xs text-muted-foreground">{timeAgo(e.ts)}</span>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

export default function DashboardPage() {
  const query = useDashboard();
  return (
    <div>
      <PageHeader
        title="Dashboard"
        description="Overview of all projects, agents and pending work."
        actions={
          <Link to="/projects/new" className={buttonVariants()}>
            <Plus className="h-4 w-4" /> New project
          </Link>
        }
      />
      <QueryView
        query={query}
        loading={<div className="grid grid-cols-2 gap-4 lg:grid-cols-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div>}
      >
        {(d) => {
          const statusData = TASK_STATUSES.map((s) => ({ name: s, value: d.tasks.by_status[s] ?? 0 })).filter((x) => x.value > 0);
          return (
            <div className="space-y-6">
              <div className="grid grid-cols-2 gap-4 lg:grid-cols-4 xl:grid-cols-6">
                <StatCard label="Projects" value={d.projects.total} hint={`${d.projects.active} active · ${d.projects.completed} completed`} icon={<FolderGit2 className="h-4 w-4" />} />
                <StatCard label="Agents" value={`${d.agents.active}/${d.agents.enabled}`} hint="working / enabled" icon={<Bot className="h-4 w-4" />} />
                <StatCard label="Tasks in progress" value={d.tasks.in_progress} hint={`${d.tasks.awaiting_review} awaiting review`} icon={<ListTodo className="h-4 w-4" />} />
                <StatCard label="Pending actions" value={d.actions.pending} hint={`${d.actions.approvals} approvals`} icon={<Inbox className="h-4 w-4" />} />
                <StatCard label="Completed tasks" value={d.tasks.by_status.completed ?? 0} icon={<CheckCircle2 className="h-4 w-4" />} />
                <StatCard
                  label="Tokens / est. cost"
                  value={formatNumber(d.usage.input_tokens + d.usage.output_tokens)}
                  hint={`${formatCost(d.usage.estimated_cost)} estimated`}
                  icon={<Coins className="h-4 w-4" />}
                />
              </div>
              {d.usage.calls_without_reported_usage > 0 && (
                <p className="text-xs text-muted-foreground">{d.usage.cost_note}</p>
              )}

              <div className="grid gap-6 lg:grid-cols-3">
                <Card className="lg:col-span-2">
                  <CardHeader title="Active projects" />
                  <CardContent className="space-y-4">
                    {d.active_projects.length === 0 ? (
                      <EmptyState title="No active projects" description="Create a project or load the sample project from Settings." />
                    ) : (
                      d.active_projects.map((p) => (
                        <Link key={p.id} to={`/projects/${p.id}`} className="block rounded-md border p-3 hover:bg-accent/40">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-medium">{p.name}</span>
                            <StatusBadge status={p.status} />
                          </div>
                          <div className="mt-2 flex items-center gap-3">
                            <Progress value={p.progress} />
                            <span className="w-10 text-right text-xs tabular-nums text-muted-foreground">{p.progress}%</span>
                          </div>
                          <p className="mt-1 text-xs text-muted-foreground">Phase: {humanize(p.phase)}</p>
                        </Link>
                      ))
                    )}
                  </CardContent>
                </Card>
                <Card>
                  <CardHeader title="Tasks by status" />
                  <CardContent className="h-64">
                    {statusData.length === 0 ? (
                      <EmptyState title="No tasks yet" />
                    ) : (
                      <ResponsiveContainer width="100%" height="100%">
                        <PieChart>
                          <Pie data={statusData} dataKey="value" nameKey="name" innerRadius={50} outerRadius={85} paddingAngle={statusData.length > 1 ? 2 : 0} isAnimationActive={false}>
                            {statusData.map((s) => <Cell key={s.name} fill={STATUS_COLORS[s.name] ?? "#94a3b8"} />)}
                          </Pie>
                          <Tooltip formatter={(v, n) => [v, humanize(String(n))]} />
                        </PieChart>
                      </ResponsiveContainer>
                    )}
                  </CardContent>
                </Card>
              </div>

              <div className="grid gap-6 lg:grid-cols-3">
                <Card className="lg:col-span-2">
                  <CardHeader title="Token usage per day" description="Tokens reported by providers, or estimated where a provider does not report usage" />
                  <CardContent className="h-64">
                    {d.usage.daily.length === 0 ? (
                      <EmptyState title="No model calls yet" />
                    ) : (
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={d.usage.daily}>
                          <CartesianGrid strokeDasharray="3 3" vertical={false} />
                          <XAxis dataKey="date" fontSize={12} />
                          <YAxis fontSize={12} tickFormatter={(v: number) => formatNumber(v)} width={70} />
                          <Tooltip formatter={(v) => formatNumber(Number(v))} />
                          <Bar dataKey="tokens" fill="hsl(243 75% 59%)" radius={[4, 4, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    )}
                  </CardContent>
                </Card>
                <LiveFeed />
              </div>

              <div className="grid gap-6 lg:grid-cols-2">
                <Card>
                  <CardHeader title="Recent agent executions" />
                  <CardContent className="space-y-2">
                    {d.recent_executions.length === 0 && <p className="text-sm text-muted-foreground">No executions yet.</p>}
                    {d.recent_executions.map((e) => (
                      <div key={e.id} className="flex items-center justify-between gap-2 text-sm">
                        <div className="min-w-0">
                          <span className="font-medium">{e.agent_name}</span>
                          <span className="text-muted-foreground"> · {e.project_name}</span>
                          {e.error && <p className="truncate text-xs text-destructive">{e.error}</p>}
                        </div>
                        <div className="flex shrink-0 items-center gap-2">
                          <StatusBadge status={e.status} />
                          <span className="text-xs text-muted-foreground">{timeAgo(e.created_at)}</span>
                        </div>
                      </div>
                    ))}
                  </CardContent>
                </Card>
                <Card>
                  <CardHeader title="Recent updates" description="From the audit log" />
                  <CardContent className="space-y-2">
                    {d.recent_updates.length === 0 && <p className="text-sm text-muted-foreground">Nothing yet.</p>}
                    {d.recent_updates.map((u) => (
                      <div key={u.id} className="flex items-center justify-between gap-2 text-sm">
                        <div className="min-w-0 truncate">
                          <span className="font-medium">{humanize(u.action)}</span>
                          <span className="text-muted-foreground"> · {u.actor_type}{u.actor_id ? `:${u.actor_id}` : ""}{u.project_name ? ` · ${u.project_name}` : ""}</span>
                        </div>
                        <span className="shrink-0 text-xs text-muted-foreground">{timeAgo(u.created_at)}</span>
                      </div>
                    ))}
                  </CardContent>
                </Card>
              </div>
            </div>
          );
        }}
      </QueryView>
    </div>
  );
}
