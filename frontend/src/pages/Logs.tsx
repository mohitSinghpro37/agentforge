import { useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "@/lib/api";
import { useAction, useExecution, useExecutions, useLogs, useProjects } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { JsonView, Pre } from "@/components/common/Text";
import { StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/input";
import { Tabs } from "@/components/ui/tabs";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { cn, formatCost, formatDate, formatNumber } from "@/lib/utils";

function ExecutionDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useExecution(id);
  const cancel = useAction(() => api.post(`/api/executions/${id}/cancel`), { invalidate: [["executions"], ["tasks"]], success: "Cancellation requested" });
  return (
    <Dialog open onClose={onClose} wide title="Execution details">
      <QueryView query={q}>
        {(x) => (
          <div className="space-y-4 text-sm">
            <div className="flex flex-wrap items-center gap-3">
              <StatusBadge status={x.status} />
              <span>{x.agent_name}</span>
              <span className="text-muted-foreground">{x.provider_name} / {x.model_name}</span>
              <span className="text-muted-foreground">attempt {x.attempt} · {x.iterations} turn(s)</span>
              {["running", "queued"].includes(x.status) && <Button size="sm" variant="destructive" onClick={() => cancel.mutate()} loading={cancel.isPending}>Cancel</Button>}
            </div>
            <div className="grid gap-2 sm:grid-cols-4">
              <div><p className="text-xs text-muted-foreground">Input tokens</p>{formatNumber(x.input_tokens)}</div>
              <div><p className="text-xs text-muted-foreground">Output tokens</p>{formatNumber(x.output_tokens)}</div>
              <div><p className="text-xs text-muted-foreground">Cost</p>{formatCost(x.estimated_cost)}{x.cost_is_estimate ? " (estimate)" : ""}</div>
              <div><p className="text-xs text-muted-foreground">Triggered by</p>{x.triggered_by}</div>
              <div><p className="text-xs text-muted-foreground">Started</p>{formatDate(x.started_at)}</div>
              <div><p className="text-xs text-muted-foreground">Ended</p>{formatDate(x.ended_at)}</div>
            </div>
            {x.error && <Pre className="border-destructive/40 text-destructive">{x.error}</Pre>}
            <div><p className="mb-1 font-medium">Log</p>
              <div className="max-h-64 space-y-0.5 overflow-auto rounded border bg-muted/30 p-2 font-mono text-xs">
                {x.logs.map((l, i) => <p key={i} className={cn(l.level === "error" && "text-destructive", l.level === "warning" && "text-amber-600")}><span className="text-muted-foreground">{l.ts.slice(11, 19)}</span> [{l.level}] {l.message}</p>)}
              </div>
            </div>
            <details><summary className="cursor-pointer font-medium">Input</summary><JsonView value={x.input} /></details>
            <details><summary className="cursor-pointer font-medium">Parsed output</summary><JsonView value={x.parsed_output} /></details>
            <details><summary className="cursor-pointer font-medium">Raw model output</summary><Pre>{x.output}</Pre></details>
          </div>
        )}
      </QueryView>
    </Dialog>
  );
}

export default function LogsPage() {
  const params = useParams();
  const projectsQ = useProjects();
  const [projectId, setProjectId] = useState(params.projectId ?? "");
  const [tab, setTab] = useState<"executions" | "lines">("executions");
  const [filters, setFilters] = useState({ status: "", q: "", level: "" });
  const [open, setOpen] = useState<string | null>(null);
  const execQ = useExecutions({ project_id: projectId || undefined, status: filters.status || undefined, q: filters.q || undefined });
  const logsQ = useLogs({ project_id: projectId || undefined, q: filters.q || undefined, level: filters.level || undefined });
  return (
    <div>
      <PageHeader title="Execution logs" description="Every agent execution with its provider, model, token usage, status and log. Secrets are redacted before storage." />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Tabs value={tab} onChange={setTab} tabs={[{ value: "executions", label: "Executions" }, { value: "lines", label: "Log lines" }]} />
        {!params.projectId && (
          <Select className="w-56" value={projectId} onChange={(e) => setProjectId(e.target.value)} aria-label="Project">
            <option value="">All projects</option>
            {(projectsQ.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        )}
        {tab === "executions" ? (
          <Select className="w-44" value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })} aria-label="Status">
            <option value="">All statuses</option>
            {["queued", "running", "completed", "failed", "cancelled", "timed_out", "waiting_input"].map((s) => <option key={s} value={s}>{s}</option>)}
          </Select>
        ) : (
          <Select className="w-36" value={filters.level} onChange={(e) => setFilters({ ...filters, level: e.target.value })} aria-label="Level">
            <option value="">All levels</option>{["info", "warning", "error"].map((s) => <option key={s}>{s}</option>)}
          </Select>
        )}
        <Input className="w-64" placeholder="Search…" value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} />
      </div>
      <Card>
        <CardContent className="p-0">
          {tab === "executions" ? (
            <QueryView query={execQ}>
              {(xs) => xs.length === 0 ? <div className="p-4"><EmptyState title="No executions" /></div> : (
                <Table>
                  <THead><TR><TH>Started</TH><TH>Agent</TH><TH>Provider / model</TH><TH>Status</TH><TH>Tokens</TH><TH>Cost</TH><TH>Error</TH></TR></THead>
                  <TBody>
                    {xs.map((x) => (
                      <TR key={x.id} className="cursor-pointer" onClick={() => setOpen(x.id)}>
                        <TD className="whitespace-nowrap text-xs">{formatDate(x.created_at)}</TD>
                        <TD>{x.agent_name}</TD>
                        <TD className="text-xs">{x.provider_name} / {x.model_name}</TD>
                        <TD><StatusBadge status={x.status} /></TD>
                        <TD className="tabular-nums">{formatNumber(x.input_tokens + x.output_tokens)}</TD>
                        <TD className="tabular-nums">{formatCost(x.estimated_cost)}</TD>
                        <TD className="max-w-xs truncate text-xs text-destructive">{x.error}</TD>
                      </TR>
                    ))}
                  </TBody>
                </Table>
              )}
            </QueryView>
          ) : (
            <QueryView query={logsQ}>
              {(lines) => lines.length === 0 ? <div className="p-4"><EmptyState title="No log lines" /></div> : (
                <div className="max-h-[70vh] overflow-auto p-3 font-mono text-xs">
                  {lines.map((l, i) => (
                    <p key={i} className={cn("cursor-pointer hover:bg-accent", l.level === "error" && "text-destructive", l.level === "warning" && "text-amber-600")} onClick={() => l.execution_id && setOpen(l.execution_id)}>
                      <span className="text-muted-foreground">{formatDate(l.ts)}</span> [{l.level}] <span className="font-semibold">{l.agent_name}</span>: {l.message}
                    </p>
                  ))}
                </div>
              )}
            </QueryView>
          )}
        </CardContent>
      </Card>
      {open && <ExecutionDialog id={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
