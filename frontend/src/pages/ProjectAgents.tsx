import { useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "@/lib/api";
import type { ProjectAgent } from "@/lib/types";
import { useAction, useProjectAgents, useProviders } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select, Switch, Textarea } from "@/components/ui/input";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { humanize } from "@/lib/utils";

function OverrideDialog({ projectId, agent, onClose }: { projectId: string; agent: ProjectAgent; onClose: () => void }) {
  const providersQ = useProviders();
  const o = agent.override;
  const [form, setForm] = useState({
    provider_id: o?.provider_id ?? "", model_name: o?.model_name ?? "", temperature: o?.temperature?.toString() ?? "",
    max_tokens: o?.max_tokens?.toString() ?? "", system_prompt_append: o?.system_prompt_append ?? "", enabled: o?.enabled ?? true,
  });
  const save = useAction(() => api.put(`/api/projects/${projectId}/agents/${agent.agent_id}/config`, {
    provider_id: form.provider_id || null, model_name: form.model_name || null,
    temperature: form.temperature === "" ? null : Number(form.temperature), max_tokens: form.max_tokens === "" ? null : Number(form.max_tokens),
    system_prompt_append: form.system_prompt_append, enabled: form.enabled,
  }), { invalidate: [["project"]], success: "Project configuration saved", onSuccess: onClose });
  return (
    <Dialog open onClose={onClose} title={`${agent.name} — project settings`} description="Overrides apply to this project only."
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={() => save.mutate()} loading={save.isPending}>Save</Button></>}>
      <div className="space-y-3">
        <Field label="Provider">
          <Select value={form.provider_id} onChange={(e) => setForm({ ...form, provider_id: e.target.value })}>
            <option value="">Agent default</option>
            {(providersQ.data?.providers ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
        <Field label="Model"><Input value={form.model_name} onChange={(e) => setForm({ ...form, model_name: e.target.value })} placeholder="Agent default" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Temperature"><Input type="number" step="0.1" value={form.temperature} onChange={(e) => setForm({ ...form, temperature: e.target.value })} /></Field>
          <Field label="Max tokens"><Input type="number" value={form.max_tokens} onChange={(e) => setForm({ ...form, max_tokens: e.target.value })} /></Field>
        </div>
        <Field label="Additional project-specific instructions"><Textarea value={form.system_prompt_append} onChange={(e) => setForm({ ...form, system_prompt_append: e.target.value })} /></Field>
      </div>
    </Dialog>
  );
}

export default function ProjectAgentsPage() {
  const { projectId = "" } = useParams();
  const q = useProjectAgents(projectId);
  const [editing, setEditing] = useState<ProjectAgent | null>(null);
  const toggle = useAction(({ id, assign }: { id: string; assign: boolean }) =>
    assign ? api.put(`/api/projects/${projectId}/agents/${id}`) : api.delete(`/api/projects/${projectId}/agents/${id}`), {
    invalidate: [["project"]], success: "Assignment updated",
  });
  return (
    <div>
      <PageHeader title="Project agents" description="Choose which agents participate in this project and override their provider, model or instructions." />
      <Card>
        <CardContent className="p-0">
          <QueryView query={q}>
            {(rows) => (
              <Table>
                <THead><TR><TH>Agent</TH><TH>Role</TH><TH>Participates</TH><TH>Override</TH><TH /></TR></THead>
                <TBody>
                  {rows.map((a) => (
                    <TR key={a.agent_id}>
                      <TD className="font-medium">{a.name}{!a.enabled && <span className="ml-1 text-xs text-muted-foreground">(disabled globally)</span>}</TD>
                      <TD>{humanize(a.role)}</TD>
                      <TD><Switch checked={a.assigned} onChange={(v) => toggle.mutate({ id: a.agent_id, assign: v })} disabled={!a.enabled} /></TD>
                      <TD className="text-xs text-muted-foreground">{a.override ? [a.override.model_name, a.override.provider_id ? "custom provider" : null, a.override.system_prompt_append ? "extra instructions" : null].filter(Boolean).join(", ") || "—" : "—"}</TD>
                      <TD><Button size="sm" variant="outline" onClick={() => setEditing(a)} disabled={!a.assigned}>Configure</Button></TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            )}
          </QueryView>
        </CardContent>
      </Card>
      {editing && <OverrideDialog projectId={projectId} agent={editing} onClose={() => setEditing(null)} />}
    </div>
  );
}
