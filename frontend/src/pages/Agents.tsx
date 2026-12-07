import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Copy, Plus, Settings2, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import type { Agent } from "@/lib/types";
import { useAction, useAgents } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { ConfirmButton } from "@/components/common/ConfirmButton";
import { Card } from "@/components/ui/card";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Switch, Textarea } from "@/components/ui/input";
import { humanize, timeAgo } from "@/lib/utils";

function CreateAgentDialog({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: "", role: "", description: "", task_types: "" });
  const create = useAction(() => api.post<Agent>("/api/agents", {
    name: form.name, role: form.role || form.name.toLowerCase().replace(/[^a-z0-9]+/g, "_"), description: form.description,
    task_types: form.task_types.split(",").map((s) => s.trim()).filter(Boolean),
  }), { invalidate: [["agents"]], success: "Agent created", onSuccess: (a) => navigate(`/agents/${a.id}`) });
  return (
    <Dialog open onClose={onClose} title="Create custom agent" description="You can configure prompt, permissions and provider on the next screen."
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={() => create.mutate()} loading={create.isPending} disabled={!form.name.trim()}>Create</Button></>}>
      <div className="space-y-3">
        <Field label="Name"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Performance Engineer Agent" /></Field>
        <Field label="Role" hint="Machine-friendly role name"><Input value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} placeholder="performance_engineer" /></Field>
        <Field label="Description"><Textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
        <Field label="Task types it can take" hint="Comma separated, e.g. testing, backend"><Input value={form.task_types} onChange={(e) => setForm({ ...form, task_types: e.target.value })} /></Field>
      </div>
    </Dialog>
  );
}

export function AgentCard({ agent }: { agent: Agent }) {
  const inv = [["agents"]];
  const toggle = useAction(() => api.post(`/api/agents/${agent.id}/${agent.enabled ? "disable" : "enable"}`), { invalidate: inv, success: agent.enabled ? "Agent disabled" : "Agent enabled" });
  const clone = useAction(() => api.post(`/api/agents/${agent.id}/clone`), { invalidate: inv, success: "Agent cloned" });
  const del = useAction(() => api.delete(`/api/agents/${agent.id}`), { invalidate: inv, success: "Agent deleted" });
  return (
    <Card className="flex flex-col p-4" data-testid={`agent-${agent.slug}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <Link to={`/agents/${agent.id}`} className="font-semibold hover:underline">{agent.name}</Link>
          <p className="text-xs text-muted-foreground">{humanize(agent.role)}{agent.project_id ? " · project-specific" : ""}</p>
        </div>
        <div className="flex items-center gap-1">
          {agent.is_builtin ? <Badge tone="accent">Built-in</Badge> : <Badge>Custom</Badge>}
        </div>
      </div>
      <p className="mt-2 line-clamp-2 flex-1 text-sm text-muted-foreground">{agent.description}</p>
      <div className="mt-3 space-y-1 text-xs">
        <div className="flex justify-between"><span className="text-muted-foreground">Provider / model</span><span className="truncate">{agent.provider_name ?? "default"} / {agent.model_name ?? "default"}</span></div>
        <div className="flex justify-between"><span className="text-muted-foreground">Current task</span><span className="truncate">{agent.current_task ? `${agent.current_task.key} ${agent.current_task.title}` : "Idle"}</span></div>
        <div className="flex justify-between"><span className="text-muted-foreground">Last run</span><span>{agent.last_execution ? <><StatusBadge status={agent.last_execution.status} /> {timeAgo(agent.last_execution.created_at)}</> : "never"}</span></div>
      </div>
      <div className="mt-3 flex items-center justify-between border-t pt-3">
        <Switch checked={agent.enabled} onChange={() => toggle.mutate()} label={agent.enabled ? "Enabled" : "Disabled"} />
        <div className="flex gap-1">
          <Link to={`/agents/${agent.id}`} className={buttonVariants({ variant: "ghost", size: "icon" })} aria-label="Configure"><Settings2 className="h-4 w-4" /></Link>
          <Button variant="ghost" size="icon" aria-label="Clone" onClick={() => clone.mutate()}><Copy className="h-4 w-4" /></Button>
          {!agent.is_builtin && (
            <ConfirmButton variant="ghost" size="icon" aria-label="Delete" title={`Delete ${agent.name}?`} confirmLabel="Delete" onConfirm={() => del.mutate()}>
              <Trash2 className="h-4 w-4" />
            </ConfirmButton>
          )}
        </div>
      </div>
    </Card>
  );
}

export default function AgentsPage() {
  const q = useAgents();
  const [creating, setCreating] = useState(false);
  return (
    <div>
      <PageHeader title="Agents" description="Built-in and custom agents. Each agent can use its own LLM provider and model."
        actions={<Button onClick={() => setCreating(true)}><Plus className="h-4 w-4" /> Custom agent</Button>} />
      <QueryView query={q}>
        {(agents) => (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {agents.map((a) => <AgentCard key={a.id} agent={a} />)}
          </div>
        )}
      </QueryView>
      {creating && <CreateAgentDialog onClose={() => setCreating(false)} />}
    </div>
  );
}
