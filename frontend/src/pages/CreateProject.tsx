import { useMemo, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Upload, X } from "lucide-react";
import { api } from "@/lib/api";
import type { Project } from "@/lib/types";
import { useAgents, useProviders } from "@/hooks/api";
import { useQueryClient } from "@tanstack/react-query";
import { PageHeader } from "@/components/common/PageHeader";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Field, Input, Select, Switch, Textarea } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { ErrorState, Notice, Spinner } from "@/components/ui/feedback";
import { toast } from "@/components/ui/toast";
import { formatBytes } from "@/lib/utils";

export const STACK_OPTIONS: Record<string, string[]> = {
  frontend: ["React", "Angular", "Vue", "Next.js", "Svelte", "None"],
  backend: ["Python / FastAPI", "Python / Django", "Java / Spring Boot", "Node.js / Express", "NestJS", ".NET", "Go", "None"],
  database: ["PostgreSQL", "MySQL", "SQL Server", "MongoDB", "SQLite", "Oracle", "None"],
  architecture: ["Layered (monolith)", "Modular monolith", "Microservices", "Event-driven", "Serverless", "Clean Architecture", "Hexagonal"],
};

function StackField({ name, value, onChange }: { name: string; value: string; onChange: (v: string) => void }) {
  const options = STACK_OPTIONS[name];
  const custom = !options.includes(value);
  return (
    <Field label={name[0].toUpperCase() + name.slice(1)}>
      <Select value={custom ? "__custom" : value} onChange={(e) => onChange(e.target.value === "__custom" ? "" : e.target.value)} aria-label={name}>
        {options.map((o) => <option key={o} value={o}>{o}</option>)}
        <option value="__custom">Other…</option>
      </Select>
      {custom && <Input className="mt-1.5" placeholder={`Custom ${name}`} value={value} onChange={(e) => onChange(e.target.value)} />}
    </Field>
  );
}

const DEFAULT_SETTINGS = {
  max_iterations: 4, max_retries: 2, task_token_budget: 200000, project_token_budget: 3000000, execution_timeout_seconds: 900,
  max_parallel_tasks: 2, auto_run: true, require_review: true, require_deployment: true, git_enabled: true, block_on_severity: "high",
};

export default function CreateProjectPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const agentsQ = useAgents();
  const providersQ = useProviders();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [stack, setStack] = useState({ frontend: "React", backend: "Python / FastAPI", database: "PostgreSQL", architecture: "Layered (monolith)" });
  const [workspacePath, setWorkspacePath] = useState("");
  const [existingRepo, setExistingRepo] = useState(false);
  const [selected, setSelected] = useState<Set<string> | null>(null);
  const [overrides, setOverrides] = useState<Record<string, { provider_id?: string; model_name?: string }>>({});
  const [settings, setSettings] = useState(DEFAULT_SETTINGS);
  const [files, setFiles] = useState<File[]>([]);
  const [startNow, setStartNow] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const globalAgents = useMemo(() => (agentsQ.data ?? []).filter((a) => a.project_id === null), [agentsQ.data]);
  const chosen = selected ?? new Set(globalAgents.filter((a) => a.enabled).map((a) => a.id));
  const providers = providersQ.data?.providers ?? [];

  const toggleAgent = (id: string) => {
    const next = new Set(chosen);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setSelected(next);
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const project = await api.post<Project>("/api/projects", {
        name, description, tech_stack: stack, workspace_path: workspacePath || null, existing_repository: existingRepo,
        agent_ids: [...chosen], settings,
        agent_overrides: Object.entries(overrides)
          .filter(([id, o]) => chosen.has(id) && (o.provider_id || o.model_name))
          .map(([agent_id, o]) => ({ agent_id, provider_id: o.provider_id || null, model_name: o.model_name || null })),
      });
      for (const f of files) await api.upload(`/api/projects/${project.id}/documents`, f);
      if (startNow && files.length > 0) await api.post(`/api/projects/${project.id}/start`);
      await qc.invalidateQueries({ queryKey: ["projects"] });
      toast.success(`Project "${project.name}" created${startNow && files.length ? " and requirement analysis started" : ""}`);
      navigate(`/projects/${project.id}`);
    } catch (err) {
      setError(err);
    } finally {
      setSubmitting(false);
    }
  };

  const num = (k: keyof typeof DEFAULT_SETTINGS) => (
    <Input type="number" min={0} value={String(settings[k])} onChange={(e) => setSettings({ ...settings, [k]: Number(e.target.value) })} />
  );

  return (
    <form onSubmit={submit} className="space-y-6">
      <PageHeader title="Create project" description="Describe the project, choose the technology stack and agents, and upload requirement documents." />
      {error ? <ErrorState error={error} /> : null}

      <Card>
        <CardHeader title="Project" />
        <CardContent className="grid gap-4 md:grid-cols-2">
          <Field label="Project name"><Input required value={name} onChange={(e) => setName(e.target.value)} placeholder="Customer portal" /></Field>
          <Field label="Workspace directory (optional)" hint="Leave empty to create one under the workspaces root. Must be inside an allowed root.">
            <Input value={workspacePath} onChange={(e) => setWorkspacePath(e.target.value)} placeholder="/absolute/path/to/workspace" />
          </Field>
          <Field label="Description" className="md:col-span-2">
            <Textarea value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What should be built and for whom?" />
          </Field>
          <Switch checked={existingRepo} onChange={setExistingRepo} label="Workspace is an existing repository (files will not be overwritten without approval)" />
        </CardContent>
      </Card>

      <Card>
        <CardHeader title="Technology stack" description="Agents generate code for the stack you choose; nothing is assumed." />
        <CardContent className="grid gap-4 md:grid-cols-4">
          {(Object.keys(stack) as (keyof typeof stack)[]).map((k) => (
            <StackField key={k} name={k} value={stack[k]} onChange={(v) => setStack({ ...stack, [k]: v })} />
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader title="Requirement documents" description="PDF, DOCX, TXT or Markdown. Text is extracted and analyzed by the Requirement Analysis Agent." />
        <CardContent className="space-y-3">
          <label className="flex cursor-pointer flex-col items-center gap-2 rounded-md border border-dashed p-6 text-sm text-muted-foreground hover:bg-accent/40">
            <Upload className="h-5 w-5" />
            <span>Click to choose files</span>
            <input
              type="file"
              multiple
              accept=".pdf,.docx,.txt,.md,.markdown"
              className="hidden"
              data-testid="file-input"
              onChange={(e) => setFiles([...files, ...Array.from(e.target.files ?? [])])}
            />
          </label>
          {files.map((f, i) => (
            <div key={i} className="flex items-center justify-between rounded border px-3 py-1.5 text-sm">
              <span>{f.name} <span className="text-muted-foreground">({formatBytes(f.size)})</span></span>
              <button type="button" aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))}><X className="h-4 w-4" /></button>
            </div>
          ))}
          <Switch checked={startNow} onChange={setStartNow} label="Start requirement analysis right after creation" />
        </CardContent>
      </Card>

      <Card>
        <CardHeader title="Agents" description="Select participating agents and, optionally, a provider/model per agent for this project." />
        <CardContent>
          {agentsQ.isPending ? <Spinner /> : agentsQ.isError ? <ErrorState error={agentsQ.error} /> : (
            <div className="divide-y">
              {globalAgents.map((a) => (
                <div key={a.id} className="grid items-center gap-3 py-2 md:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1fr)]">
                  <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={chosen.has(a.id)} onChange={() => toggleAgent(a.id)} disabled={!a.enabled} aria-label={a.name} />
                    <span className="font-medium">{a.name}</span>
                    {!a.enabled && <span className="text-xs text-muted-foreground">(disabled)</span>}
                  </label>
                  <Select
                    value={overrides[a.id]?.provider_id ?? ""}
                    onChange={(e) => setOverrides({ ...overrides, [a.id]: { ...overrides[a.id], provider_id: e.target.value } })}
                    disabled={!chosen.has(a.id)}
                    aria-label={`${a.name} provider`}
                  >
                    <option value="">Agent default ({a.provider_name ?? "default provider"})</option>
                    {providers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </Select>
                  <Input
                    placeholder={a.model_name ?? "provider default model"}
                    value={overrides[a.id]?.model_name ?? ""}
                    onChange={(e) => setOverrides({ ...overrides, [a.id]: { ...overrides[a.id], model_name: e.target.value } })}
                    disabled={!chosen.has(a.id)}
                    aria-label={`${a.name} model`}
                  />
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader title="Execution settings" description="Limits that keep agent loops bounded." />
        <CardContent className="grid gap-4 md:grid-cols-4">
          <Field label="Max LLM turns per execution">{num("max_iterations")}</Field>
          <Field label="Max retries per task">{num("max_retries")}</Field>
          <Field label="Token budget per task">{num("task_token_budget")}</Field>
          <Field label="Token budget per project">{num("project_token_budget")}</Field>
          <Field label="Execution timeout (s)">{num("execution_timeout_seconds")}</Field>
          <Field label="Parallel tasks">{num("max_parallel_tasks")}</Field>
          <Field label="Block review on severity ≥">
            <Select value={settings.block_on_severity} onChange={(e) => setSettings({ ...settings, block_on_severity: e.target.value })}>
              {["critical", "high", "medium", "low"].map((s) => <option key={s}>{s}</option>)}
            </Select>
          </Field>
          <div className="space-y-2 md:col-span-4">
            <Switch checked={settings.auto_run} onChange={(v) => setSettings({ ...settings, auto_run: v })} label="Run ready tasks automatically" />
            <br />
            <Switch checked={settings.require_review} onChange={(v) => setSettings({ ...settings, require_review: v })} label="Code tasks must pass quality gates" />
            <br />
            <Switch checked={settings.require_deployment} onChange={(v) => setSettings({ ...settings, require_deployment: v })} label="Require deployment preparation" />
            <br />
            <Switch checked={settings.git_enabled} onChange={(v) => setSettings({ ...settings, git_enabled: v })} label="Commit generated files to a local git repository" />
          </div>
        </CardContent>
      </Card>

      {providers.length > 0 && providers.every((p) => p.provider_type === "mock") && (
        <Notice tone="warning">
          Only the mock provider is configured. It produces deterministic template output for demos and tests, not real AI work.
          Add a real provider under LLM providers.
        </Notice>
      )}

      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={() => navigate(-1)}>Cancel</Button>
        <Button type="submit" loading={submitting} disabled={!name.trim()}>Create project</Button>
      </div>
    </form>
  );
}
