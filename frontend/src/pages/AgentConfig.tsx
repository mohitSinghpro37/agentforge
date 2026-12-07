import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "@/lib/api";
import type { Agent } from "@/lib/types";
import { useAction, useAgent, useAgentExecutions, useAgents, useProviders } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Switch, Textarea } from "@/components/ui/input";
import { Notice } from "@/components/ui/feedback";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { formatDate, formatNumber, humanize, TASK_TYPES } from "@/lib/utils";

const PERMISSION_LABELS: Record<string, string> = {
  read_files: "Read workspace files", write_files: "Write workspace files", run_commands: "Propose commands (policy-checked)",
  create_tasks: "Create tasks", message_agents: "Message other agents", request_human_input: "Ask the user", record_decisions: "Record architecture decisions",
};

function AgentForm({ agent }: { agent: Agent }) {
  const providersQ = useProviders();
  const agentsQ = useAgents();
  const [form, setForm] = useState(agent);
  useEffect(() => setForm(agent), [agent]);
  const save = useAction(() => api.patch(`/api/agents/${agent.id}`, {
    name: form.name, description: form.description, role: form.role, system_prompt: form.system_prompt,
    responsibilities: form.responsibilities, skills: form.skills, tools: form.tools, task_types: form.task_types,
    permissions: form.permissions, provider_id: form.provider_id, model_name: form.model_name, temperature: form.temperature,
    max_tokens: form.max_tokens, reports_to_id: form.reports_to_id,
  }), { invalidate: [["agents"]], success: "Agent saved" });
  const clearMemory = useAction(() => api.delete(`/api/agents/${agent.id}/memory`), { invalidate: [["agents"]], success: "Memory cleared" });
  const provider = providersQ.data?.providers.find((p) => p.id === form.provider_id);
  const list = (k: "responsibilities" | "skills" | "tools") => (
    <Textarea value={form[k].join("\n")} onChange={(e) => setForm({ ...form, [k]: e.target.value.split("\n") })} onBlur={() => setForm({ ...form, [k]: form[k].map((s) => s.trim()).filter(Boolean) })} />
  );

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Identity" />
        <CardContent className="grid gap-4 md:grid-cols-2">
          <Field label="Name"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="Role"><Input value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} /></Field>
          <Field label="Description" className="md:col-span-2"><Textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
          <Field label="Reports to">
            <Select value={form.reports_to_id ?? ""} onChange={(e) => setForm({ ...form, reports_to_id: e.target.value || null })}>
              <option value="">Nobody</option>
              {(agentsQ.data ?? []).filter((a) => a.id !== agent.id).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </Select>
          </Field>
        </CardContent>
      </Card>
      <Card>
        <CardHeader title="Model" description="Each agent can use a different provider and model. Leave empty to use the default provider." />
        <CardContent className="grid gap-4 md:grid-cols-4">
          <Field label="Provider">
            <Select value={form.provider_id ?? ""} onChange={(e) => setForm({ ...form, provider_id: e.target.value || null })}>
              <option value="">Default provider</option>
              {(providersQ.data?.providers ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}{p.enabled ? "" : " (disabled)"}</option>)}
            </Select>
          </Field>
          <Field label="Model" hint={provider?.default_model ? `Provider default: ${provider.default_model}` : undefined}>
            <Input list="model-options" value={form.model_name ?? ""} onChange={(e) => setForm({ ...form, model_name: e.target.value || null })} />
            <datalist id="model-options">{(provider?.available_models ?? []).map((m) => <option key={m} value={m} />)}</datalist>
          </Field>
          <Field label="Temperature" hint="Ignored by providers that do not support it">
            <Input type="number" step="0.1" min={0} max={2} value={form.temperature} onChange={(e) => setForm({ ...form, temperature: Number(e.target.value) })} />
          </Field>
          <Field label="Max output tokens"><Input type="number" min={256} value={form.max_tokens} onChange={(e) => setForm({ ...form, max_tokens: Number(e.target.value) })} /></Field>
        </CardContent>
      </Card>
      <Card>
        <CardHeader title="Instructions" />
        <CardContent className="grid gap-4 md:grid-cols-2">
          <Field label="System prompt" className="md:col-span-2"><Textarea className="min-h-[220px] font-mono text-xs" value={form.system_prompt} onChange={(e) => setForm({ ...form, system_prompt: e.target.value })} /></Field>
          <Field label="Responsibilities (one per line)">{list("responsibilities")}</Field>
          <Field label="Skills (one per line)">{list("skills")}</Field>
          <Field label="Tools (one per line)">{list("tools")}</Field>
          <Field label="Task types">
            <div className="flex flex-wrap gap-1.5">
              {TASK_TYPES.map((t) => {
                const on = form.task_types.includes(t);
                return (
                  <button key={t} type="button" onClick={() => setForm({ ...form, task_types: on ? form.task_types.filter((x) => x !== t) : [...form.task_types, t] })}>
                    <Badge tone={on ? "accent" : "neutral"}>{humanize(t)}</Badge>
                  </button>
                );
              })}
            </div>
          </Field>
        </CardContent>
      </Card>
      <Card>
        <CardHeader title="Permissions" description="Least privilege: actions outside these permissions are rejected and logged." />
        <CardContent className="grid gap-3 md:grid-cols-2">
          {Object.keys(PERMISSION_LABELS).map((k) => (
            <Switch key={k} checked={!!form.permissions[k]} onChange={(v) => setForm({ ...form, permissions: { ...form.permissions, [k]: v } })} label={PERMISSION_LABELS[k]} />
          ))}
          <Notice className="md:col-span-2">Commands are always checked against the execution policy. Installs, deployments, pushes and unknown programs need your approval; dangerous programs are denied.</Notice>
        </CardContent>
      </Card>
      <Card>
        <CardHeader title="Memory" description="Notes the agent carries between executions" actions={<Button size="sm" variant="outline" onClick={() => clearMemory.mutate()} disabled={!agent.memory.length}>Clear</Button>} />
        <CardContent className="space-y-1 text-sm">
          {agent.memory.length === 0 ? <p className="text-muted-foreground">Empty.</p> : agent.memory.map((m, i) => <p key={i}>• {m.note}</p>)}
        </CardContent>
      </Card>
      <div className="flex justify-end"><Button onClick={() => save.mutate()} loading={save.isPending}>Save changes</Button></div>
    </div>
  );
}

export default function AgentConfigPage() {
  const { agentId = "" } = useParams();
  const q = useAgent(agentId);
  const execQ = useAgentExecutions(agentId);
  return (
    <QueryView query={q}>
      {(agent) => (
        <div>
          <PageHeader title={agent.name} description={<>{agent.is_builtin ? "Built-in agent" : "Custom agent"} · <StatusBadge status={agent.enabled ? "available" : "cancelled"} /></>} />
          <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_420px]">
            <AgentForm agent={agent} />
            <Card className="h-fit">
              <CardHeader title="Execution history" />
              <CardContent className="p-0">
                <QueryView query={execQ}>
                  {(xs) => (
                    <Table>
                      <THead><TR><TH>When</TH><TH>Status</TH><TH>Tokens</TH></TR></THead>
                      <TBody>
                        {xs.slice(0, 30).map((x) => (
                          <TR key={x.id}><TD className="text-xs">{formatDate(x.created_at)}</TD><TD><StatusBadge status={x.status} /></TD><TD className="tabular-nums">{formatNumber(x.input_tokens + x.output_tokens)}</TD></TR>
                        ))}
                      </TBody>
                    </Table>
                  )}
                </QueryView>
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </QueryView>
  );
}
