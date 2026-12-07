import { useMemo, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { KanbanSquare, List, Play, Plus } from "lucide-react";
import { api } from "@/lib/api";
import type { Agent, Task } from "@/lib/types";
import { useAction, useAgents, useEpics, useTaskExecutions, useTaskFiles, useTaskHistory, useTaskReviews, useTasks } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { Pre } from "@/components/common/Text";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select, Switch, Textarea } from "@/components/ui/input";
import { Tabs } from "@/components/ui/tabs";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Progress } from "@/components/ui/feedback";
import { cn, formatDate, formatNumber, humanize, PRIORITIES, TASK_STATUSES, TASK_TYPES, timeAgo } from "@/lib/utils";

const INVALIDATE = [["tasks"], ["task"], ["project"], ["dashboard"], ["actions"]];

function TaskCard({ task, onOpen }: { task: Task; onOpen: () => void }) {
  return (
    <div
      draggable
      onDragStart={(e) => e.dataTransfer.setData("text/task-id", task.id)}
      onClick={onOpen}
      className="cursor-pointer rounded-md border bg-card p-2.5 text-sm shadow-sm hover:shadow"
      data-testid={`task-card-${task.key}`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-xs text-muted-foreground">{task.key}</span>
        <StatusBadge status={task.priority} />
      </div>
      <p className="mt-1 font-medium leading-snug">{task.title}</p>
      <div className="mt-2 flex items-center justify-between text-xs text-muted-foreground">
        <span className="truncate">{task.assigned_to_user ? "You" : task.assigned_agent_name ?? "Unassigned"}</span>
        <span>{humanize(task.task_type)}</span>
      </div>
      {task.status === "in_progress" && <Progress value={task.progress || 10} className="mt-2 h-1" />}
    </div>
  );
}

function Kanban({ tasks, onOpen }: { tasks: Task[]; onOpen: (t: Task) => void }) {
  const move = useAction(({ id, status }: { id: string; status: string }) => api.post(`/api/tasks/${id}/status`, { status }), {
    invalidate: INVALIDATE, success: "Task status updated",
  });
  const [over, setOver] = useState<string | null>(null);
  return (
    <div className="flex gap-3 overflow-x-auto pb-4">
      {TASK_STATUSES.map((status) => {
        const col = tasks.filter((t) => t.status === status);
        return (
          <div
            key={status}
            className={cn("flex w-64 shrink-0 flex-col rounded-lg bg-muted/50 p-2", over === status && "ring-2 ring-primary")}
            onDragOver={(e) => { e.preventDefault(); setOver(status); }}
            onDragLeave={() => setOver(null)}
            onDrop={(e) => {
              setOver(null);
              const id = e.dataTransfer.getData("text/task-id");
              const t = tasks.find((x) => x.id === id);
              if (t && t.status !== status) move.mutate({ id, status });
            }}
            data-testid={`column-${status}`}
          >
            <div className="mb-2 flex items-center justify-between px-1">
              <StatusBadge status={status} />
              <span className="text-xs text-muted-foreground">{col.length}</span>
            </div>
            <div className="flex min-h-[80px] flex-col gap-2">
              {col.map((t) => <TaskCard key={t.id} task={t} onOpen={() => onOpen(t)} />)}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function TaskList({ tasks, onOpen }: { tasks: Task[]; onOpen: (t: Task) => void }) {
  return (
    <Table>
      <THead><TR><TH>Key</TH><TH>Title</TH><TH>Type</TH><TH>Assignee</TH><TH>Priority</TH><TH>Status</TH><TH>Tokens</TH><TH>Updated</TH></TR></THead>
      <TBody>
        {tasks.map((t) => (
          <TR key={t.id} className="cursor-pointer" onClick={() => onOpen(t)}>
            <TD className="font-mono text-xs">{t.key}</TD>
            <TD className="font-medium">{t.title}</TD>
            <TD>{humanize(t.task_type)}</TD>
            <TD>{t.assigned_to_user ? "You" : t.assigned_agent_name ?? "—"}</TD>
            <TD><StatusBadge status={t.priority} /></TD>
            <TD><StatusBadge status={t.status} /></TD>
            <TD className="tabular-nums">{formatNumber(t.tokens_used)}</TD>
            <TD className="text-xs text-muted-foreground">{timeAgo(t.updated_at)}</TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}

function CreateTaskDialog({ projectId, agents, tasks, onClose }: { projectId: string; agents: Agent[]; tasks: Task[]; onClose: () => void }) {
  const epicsQ = useEpics(projectId);
  const [form, setForm] = useState({
    title: "", description: "", task_type: "backend", priority: "medium", assigned_agent_id: "", assigned_to_user: false,
    acceptance: "", expected_output: "", review_required: true, epic_id: "", depends_on: [] as string[],
  });
  const create = useAction(() => api.post(`/api/projects/${projectId}/tasks`, {
    title: form.title, description: form.description, task_type: form.task_type, priority: form.priority,
    assigned_agent_id: form.assigned_to_user ? null : form.assigned_agent_id || null, assigned_to_user: form.assigned_to_user,
    acceptance_criteria: form.acceptance.split("\n").map((s) => s.trim()).filter(Boolean), expected_output: form.expected_output,
    review_required: form.review_required, epic_id: form.epic_id || null, depends_on: form.depends_on,
  }), { invalidate: INVALIDATE, success: "Task created", onSuccess: onClose });
  return (
    <Dialog open onClose={onClose} title="Create task" wide footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={() => create.mutate()} loading={create.isPending} disabled={!form.title.trim()}>Create</Button></>}>
      <div className="grid gap-3 md:grid-cols-2">
        <Field label="Title" className="md:col-span-2"><Input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
        <Field label="Description" className="md:col-span-2"><Textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
        <Field label="Type"><Select value={form.task_type} onChange={(e) => setForm({ ...form, task_type: e.target.value })}>{TASK_TYPES.map((t) => <option key={t} value={t}>{humanize(t)}</option>)}</Select></Field>
        <Field label="Priority"><Select value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>{PRIORITIES.map((p) => <option key={p}>{p}</option>)}</Select></Field>
        <Field label="Assigned agent">
          <Select value={form.assigned_agent_id} disabled={form.assigned_to_user} onChange={(e) => setForm({ ...form, assigned_agent_id: e.target.value })}>
            <option value="">Unassigned</option>
            {agents.filter((a) => a.enabled).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </Select>
        </Field>
        <Field label="Epic">
          <Select value={form.epic_id} onChange={(e) => setForm({ ...form, epic_id: e.target.value })}>
            <option value="">None</option>
            {(epicsQ.data ?? []).map((e) => <option key={e.id} value={e.id}>{e.title}</option>)}
          </Select>
        </Field>
        <Field label="Acceptance criteria (one per line)" className="md:col-span-2"><Textarea value={form.acceptance} onChange={(e) => setForm({ ...form, acceptance: e.target.value })} /></Field>
        <Field label="Expected output" className="md:col-span-2"><Input value={form.expected_output} onChange={(e) => setForm({ ...form, expected_output: e.target.value })} /></Field>
        <Field label="Depends on" className="md:col-span-2">
          <select multiple className="h-28 w-full rounded-md border bg-background p-1 text-sm" value={form.depends_on}
            onChange={(e) => setForm({ ...form, depends_on: Array.from(e.target.selectedOptions).map((o) => o.value) })}>
            {tasks.map((t) => <option key={t.id} value={t.id}>{t.key} {t.title}</option>)}
          </select>
        </Field>
        <Switch checked={form.assigned_to_user} onChange={(v) => setForm({ ...form, assigned_to_user: v })} label="Assign to me (human task)" />
        <Switch checked={form.review_required} onChange={(v) => setForm({ ...form, review_required: v })} label="Requires quality-gate review" />
      </div>
    </Dialog>
  );
}

function TaskDetail({ task, tasks, agents, onClose }: { task: Task; tasks: Task[]; agents: Agent[]; onClose: () => void }) {
  const [tab, setTab] = useState<"details" | "history" | "executions" | "files" | "reviews">("details");
  const historyQ = useTaskHistory(task.id);
  const execQ = useTaskExecutions(task.id);
  const filesQ = useTaskFiles(task.id);
  const reviewsQ = useTaskReviews(task.id);
  const [dep, setDep] = useState("");
  const [comment, setComment] = useState("");
  const run = useAction(() => api.post(`/api/tasks/${task.id}/run`), { invalidate: INVALIDATE, success: "Execution started" });
  const status = useAction((s: string) => api.post(`/api/tasks/${task.id}/status`, { status: s, comment: comment || null }), { invalidate: INVALIDATE, success: "Status updated" });
  const assign = useAction((v: string) => api.post(`/api/tasks/${task.id}/assign`, v === "__user" ? { to_user: true } : { agent_id: v || null }), { invalidate: INVALIDATE, success: "Assignment updated" });
  const approve = useAction(() => api.post(`/api/tasks/${task.id}/approve`), { invalidate: INVALIDATE, success: "Task approved" });
  const reject = useAction(() => api.post(`/api/tasks/${task.id}/reject?comment=${encodeURIComponent(comment)}`), { invalidate: INVALIDATE, success: "Task sent back with feedback" });
  const addDep = useAction(() => api.post(`/api/tasks/${task.id}/dependencies`, { depends_on_id: dep }), { invalidate: INVALIDATE, success: "Dependency added", onSuccess: () => setDep("") });
  const rmDep = useAction((id: string) => api.delete(`/api/tasks/${task.id}/dependencies/${id}`), { invalidate: INVALIDATE, success: "Dependency removed" });
  const byId = useMemo(() => Object.fromEntries(tasks.map((t) => [t.id, t])), [tasks]);

  return (
    <Dialog open onClose={onClose} wide title={<span><span className="font-mono text-sm text-muted-foreground">{task.key}</span> {task.title}</span>}
      description={<span className="flex flex-wrap items-center gap-2"><StatusBadge status={task.status} /><StatusBadge status={task.priority} /><Badge>{humanize(task.task_type)}</Badge>{task.review_required && <Badge tone="accent">Review required</Badge>}</span>}>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {["ready", "backlog", "blocked", "failed", "changes_requested"].includes(task.status) && task.assigned_agent_id && (
          <Button size="sm" onClick={() => run.mutate()} loading={run.isPending}><Play className="h-3.5 w-3.5" /> Run now</Button>
        )}
        {["awaiting_review", "awaiting_human", "changes_requested"].includes(task.status) && (
          <>
            <Button size="sm" variant="success" onClick={() => approve.mutate()} loading={approve.isPending}>Approve output</Button>
            <Button size="sm" variant="outline" onClick={() => reject.mutate()} disabled={!comment.trim()} loading={reject.isPending}>Reject with feedback</Button>
          </>
        )}
        <Select className="h-8 w-48" value="" onChange={(e) => e.target.value && status.mutate(e.target.value)} aria-label="Change status">
          <option value="">Set status…</option>
          {TASK_STATUSES.filter((s) => s !== task.status && s !== "in_progress").map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
        </Select>
        <Select className="h-8 w-56" value={task.assigned_to_user ? "__user" : task.assigned_agent_id ?? ""} onChange={(e) => assign.mutate(e.target.value)} aria-label="Assignee">
          <option value="">Unassigned</option>
          <option value="__user">Me (human)</option>
          {agents.filter((a) => a.enabled).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </Select>
      </div>
      <Input className="mb-4" placeholder="Comment / feedback (used for status changes and rejections)" value={comment} onChange={(e) => setComment(e.target.value)} />
      <Tabs value={tab} onChange={setTab} className="mb-4" tabs={[
        { value: "details", label: "Details" }, { value: "history", label: "History", count: historyQ.data?.length },
        { value: "executions", label: "Executions", count: execQ.data?.length }, { value: "files", label: "Files", count: filesQ.data?.length },
        { value: "reviews", label: "Reviews", count: reviewsQ.data?.length },
      ]} />
      {tab === "details" && (
        <div className="space-y-4 text-sm">
          <p className="whitespace-pre-wrap">{task.description || "No description."}</p>
          <div className="grid gap-2 sm:grid-cols-3">
            <div><p className="text-xs text-muted-foreground">Phase</p>{humanize(task.phase)}</div>
            <div><p className="text-xs text-muted-foreground">Complexity</p>{task.complexity}</div>
            <div><p className="text-xs text-muted-foreground">Retries</p>{task.retry_count}</div>
            <div><p className="text-xs text-muted-foreground">Tokens used</p>{formatNumber(task.tokens_used)}</div>
            <div><p className="text-xs text-muted-foreground">Started</p>{formatDate(task.started_at)}</div>
            <div><p className="text-xs text-muted-foreground">Completed</p>{formatDate(task.completed_at)}</div>
          </div>
          {task.acceptance_criteria.length > 0 && (
            <div><p className="font-medium">Acceptance criteria</p><ul className="ml-5 list-disc">{task.acceptance_criteria.map((c, i) => <li key={i}>{c}</li>)}</ul></div>
          )}
          {task.expected_output && <div><p className="font-medium">Expected output</p><p>{task.expected_output}</p></div>}
          <div>
            <p className="font-medium">Dependencies</p>
            {task.depends_on.length === 0 && <p className="text-muted-foreground">None</p>}
            <ul className="space-y-1">
              {task.depends_on.map((id) => (
                <li key={id} className="flex items-center gap-2">
                  <span className="font-mono text-xs">{byId[id]?.key}</span> {byId[id]?.title ?? id} <StatusBadge status={byId[id]?.status} />
                  <Button size="sm" variant="ghost" onClick={() => rmDep.mutate(id)}>Remove</Button>
                </li>
              ))}
            </ul>
            <div className="mt-2 flex gap-2">
              <Select className="h-8" value={dep} onChange={(e) => setDep(e.target.value)} aria-label="Add dependency">
                <option value="">Add dependency…</option>
                {tasks.filter((t) => t.id !== task.id && !task.depends_on.includes(t.id)).map((t) => <option key={t.id} value={t.id}>{t.key} {t.title}</option>)}
              </Select>
              <Button size="sm" variant="outline" disabled={!dep} onClick={() => addDep.mutate()}>Add</Button>
            </div>
          </div>
          {task.actual_output && <div><p className="font-medium">Actual output</p><Pre>{task.actual_output}</Pre></div>}
        </div>
      )}
      {tab === "history" && (
        <QueryView query={historyQ}>
          {(h) => (
            <ol className="space-y-2 text-sm">
              {h.map((e) => (
                <li key={e.id} className="flex gap-3">
                  <span className="w-36 shrink-0 text-xs text-muted-foreground">{formatDate(e.created_at)}</span>
                  <span><span className="font-medium">{humanize(e.event)}</span>{e.to_status && <> → <StatusBadge status={e.to_status} /></>} <span className="text-muted-foreground">by {e.actor}</span>{e.detail && <span className="block text-muted-foreground">{e.detail}</span>}</span>
                </li>
              ))}
            </ol>
          )}
        </QueryView>
      )}
      {tab === "executions" && (
        <QueryView query={execQ}>
          {(xs) => xs.length === 0 ? <p className="text-sm text-muted-foreground">No executions.</p> : (
            <div className="space-y-3">
              {xs.map((x) => (
                <details key={x.id} className="rounded border p-2 text-sm">
                  <summary className="flex cursor-pointer flex-wrap items-center gap-2">
                    <StatusBadge status={x.status} /> {x.agent_name} · {x.provider_name}/{x.model_name} · {formatNumber(x.input_tokens + x.output_tokens)} tokens · {timeAgo(x.created_at)}
                  </summary>
                  {x.error && <p className="mt-2 text-destructive">{x.error}</p>}
                  <div className="mt-2 space-y-1">{x.logs.map((l, i) => <p key={i} className="font-mono text-xs"><span className="text-muted-foreground">{l.ts.slice(11, 19)}</span> [{l.level}] {l.message}</p>)}</div>
                </details>
              ))}
            </div>
          )}
        </QueryView>
      )}
      {tab === "files" && (
        <QueryView query={filesQ}>
          {(fs) => fs.length === 0 ? <p className="text-sm text-muted-foreground">No files written by this task.</p> : (
            <ul className="space-y-1 text-sm">{fs.map((f, i) => <li key={i} className="flex justify-between"><span className="font-mono text-xs">{f.path}</span><span className="text-xs text-muted-foreground">{f.operation} v{f.version}{f.git_commit ? ` · ${f.git_commit.slice(0, 8)}` : ""}</span></li>)}</ul>
          )}
        </QueryView>
      )}
      {tab === "reviews" && (
        <QueryView query={reviewsQ}>
          {(rs) => rs.length === 0 ? <p className="text-sm text-muted-foreground">No reviews.</p> : (
            <div className="space-y-2">{rs.map((r) => (
              <div key={r.id} className="rounded border p-2 text-sm">
                <div className="flex items-center justify-between"><StatusBadge status={r.result ?? r.status} /><span className="text-xs text-muted-foreground">{formatDate(r.created_at)}</span></div>
                <p className="mt-1">{r.summary}</p>
                <div className="mt-1 flex flex-wrap gap-1">{r.stages.map((s) => <Badge key={s.stage} tone={s.status === "passed" ? "success" : s.status === "failed" || s.status === "error" ? "danger" : "neutral"}>{humanize(s.stage)}</Badge>)}</div>
              </div>
            ))}</div>
          )}
        </QueryView>
      )}
    </Dialog>
  );
}

export default function TasksPage() {
  const { projectId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const tasksQ = useTasks(projectId);
  const agentsQ = useAgents(projectId);
  const [view, setView] = useState<"board" | "list">("board");
  const [creating, setCreating] = useState(false);
  const [filters, setFilters] = useState({ q: "", agent: "", priority: "", type: "" });
  const openId = params.get("task");

  const tasks = useMemo(() => (tasksQ.data ?? []).filter((t) =>
    (!filters.q || `${t.key} ${t.title}`.toLowerCase().includes(filters.q.toLowerCase())) &&
    (!filters.agent || (filters.agent === "__user" ? t.assigned_to_user : t.assigned_agent_id === filters.agent)) &&
    (!filters.priority || t.priority === filters.priority) &&
    (!filters.type || t.task_type === filters.type)), [tasksQ.data, filters]);
  const open = (tasksQ.data ?? []).find((t) => t.id === openId);
  const agents = agentsQ.data ?? [];

  return (
    <div>
      <PageHeader title="Tasks" description="Tasks planned by the Project Manager Agent and created by you or other agents. Drag cards to change status."
        actions={<>
          <Tabs value={view} onChange={setView} tabs={[{ value: "board", label: <span className="inline-flex items-center gap-1"><KanbanSquare className="h-3.5 w-3.5" />Board</span> }, { value: "list", label: <span className="inline-flex items-center gap-1"><List className="h-3.5 w-3.5" />List</span> }]} />
          <Button onClick={() => setCreating(true)}><Plus className="h-4 w-4" /> New task</Button>
        </>} />
      <div className="mb-4 flex flex-wrap gap-2">
        <Input className="w-60" placeholder="Search tasks…" value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} />
        <Select className="w-52" value={filters.agent} onChange={(e) => setFilters({ ...filters, agent: e.target.value })} aria-label="Filter by assignee">
          <option value="">All assignees</option><option value="__user">Me</option>
          {agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </Select>
        <Select className="w-40" value={filters.priority} onChange={(e) => setFilters({ ...filters, priority: e.target.value })} aria-label="Filter by priority">
          <option value="">All priorities</option>{PRIORITIES.map((p) => <option key={p}>{p}</option>)}
        </Select>
        <Select className="w-48" value={filters.type} onChange={(e) => setFilters({ ...filters, type: e.target.value })} aria-label="Filter by type">
          <option value="">All types</option>{TASK_TYPES.map((t) => <option key={t} value={t}>{humanize(t)}</option>)}
        </Select>
      </div>
      <QueryView query={tasksQ}>
        {() => view === "board"
          ? <Kanban tasks={tasks} onOpen={(t) => setParams({ task: t.id })} />
          : <TaskList tasks={tasks} onOpen={(t) => setParams({ task: t.id })} />}
      </QueryView>
      {open && <TaskDetail task={open} tasks={tasksQ.data ?? []} agents={agents} onClose={() => setParams({})} />}
      {creating && <CreateTaskDialog projectId={projectId} agents={agents} tasks={tasksQ.data ?? []} onClose={() => setCreating(false)} />}
    </div>
  );
}
