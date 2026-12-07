import { useState } from "react";
import { KeyRound, Plus, Star, Trash2, Zap } from "lucide-react";
import { api } from "@/lib/api";
import type { Provider, ProviderTestResult, ProviderType } from "@/lib/types";
import { useAction, useProviders, useProviderTypes } from "@/hooks/api";
import { useQuery } from "@tanstack/react-query";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { ConfirmButton } from "@/components/common/ConfirmButton";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Notice } from "@/components/ui/feedback";
import { Field, Input, Select, Switch } from "@/components/ui/input";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { formatDate, humanize } from "@/lib/utils";

/** Non-secret, provider-specific options shown in the form. */
const OPTION_FIELDS: Record<string, { key: string; label: string; hint?: string; type?: "bool" | "text" }[]> = {
  anthropic: [
    { key: "effort", label: "Effort (optional)", hint: "low / medium / high / xhigh / max — leave empty for the model default" },
    { key: "refusal_fallback", label: "Server-side refusal fallback for models that support it", type: "bool" },
  ],
  azure_openai: [{ key: "api_version", label: "API version", hint: "e.g. 2024-10-21" }],
  claude_code_cli: [
    { key: "cli_path", label: "CLI path", hint: "Defaults to `claude` on PATH. Uses the CLI's own login." },
  ],
  ollama: [{ key: "num_ctx", label: "Context window (num_ctx)" }],
  openai_compatible: [
    { key: "disable_json_mode", label: "Do not request JSON mode", type: "bool" },
    { key: "omit_temperature", label: "Do not send temperature", type: "bool" },
  ],
  openai: [{ key: "use_max_completion_tokens", label: "Use max_completion_tokens (reasoning models)", type: "bool" }],
};

function ProviderDialog({ provider, types, onClose }: { provider: Provider | null; types: ProviderType[]; onClose: () => void }) {
  const [type, setType] = useState(provider?.provider_type ?? types[0]?.type ?? "anthropic");
  const meta = types.find((t) => t.type === type);
  const [form, setForm] = useState({
    name: provider?.name ?? "", base_url: provider?.base_url ?? "", default_model: provider?.default_model ?? "",
    credential_env_var: provider?.credential_env_var ?? "", api_key: "", enabled: provider?.enabled ?? true,
    config: { ...(provider?.config ?? {}) } as Record<string, unknown>, clear_api_key: false,
  });
  const body = {
    name: form.name, base_url: form.base_url || null, default_model: form.default_model || null,
    credential_env_var: form.credential_env_var || (provider ? "" : null), enabled: form.enabled, config: form.config,
    ...(form.api_key ? { api_key: form.api_key } : {}), ...(form.clear_api_key ? { clear_api_key: true } : {}),
  };
  const save = useAction(() => provider ? api.patch(`/api/providers/${provider.id}`, body) : api.post("/api/providers", { ...body, provider_type: type }), {
    invalidate: [["providers"]], success: provider ? "Provider updated" : "Provider added", onSuccess: onClose,
  });
  return (
    <Dialog open onClose={onClose} title={provider ? `Edit ${provider.name}` : "Add LLM provider"} wide
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={() => save.mutate()} loading={save.isPending} disabled={!form.name.trim()}>Save</Button></>}>
      <div className="grid gap-4 md:grid-cols-2">
        <Field label="Provider type">
          <Select value={type} disabled={!!provider} onChange={(e) => {
            const t = types.find((x) => x.type === e.target.value);
            setType(e.target.value);
            setForm({ ...form, base_url: t?.default_base_url ?? "", default_model: t?.suggested_models[0] ?? "", credential_env_var: t?.default_env_var ?? "", config: {} });
          }}>
            {types.map((t) => <option key={t.type} value={t.type}>{t.display_name}</option>)}
          </Select>
        </Field>
        <Field label="Name"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder={meta?.display_name} /></Field>
        <Field label="Base URL" hint={meta?.default_base_url ? `Default: ${meta.default_base_url}` : "Leave empty for the provider default"}>
          <Input value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} />
        </Field>
        <Field label="Default model" hint={meta?.suggested_models.length ? `Suggested: ${meta.suggested_models.join(", ")}` : undefined}>
          <Input value={form.default_model} onChange={(e) => setForm({ ...form, default_model: e.target.value })} />
        </Field>
        {meta?.requires_api_key !== false && (
          <>
            <Field label="API key" hint={provider?.has_credentials ? `Stored (${provider.credential_source}${provider.credential_hint ? `, ${provider.credential_hint}` : ""}). Leave empty to keep it.` : "Stored encrypted on this machine. Never shown again."}>
              <Input type="password" autoComplete="off" value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} placeholder="••••••••" />
            </Field>
            <Field label="…or read the key from environment variable" hint="Preferred: the key never enters the database.">
              <Input value={form.credential_env_var} onChange={(e) => setForm({ ...form, credential_env_var: e.target.value.toUpperCase() })} placeholder={meta?.default_env_var ?? "MY_API_KEY"} />
            </Field>
            {provider?.credential_source === "stored" && <Switch checked={form.clear_api_key} onChange={(v) => setForm({ ...form, clear_api_key: v })} label="Remove the stored key" />}
          </>
        )}
        {type === "azure_openai" && (
          <Field label="Deployments (model=deployment, comma separated)" className="md:col-span-2">
            <Input value={Object.entries((form.config.deployments as Record<string, string>) ?? {}).map(([k, v]) => `${k}=${v}`).join(", ")}
              onChange={(e) => setForm({ ...form, config: { ...form.config, deployments: Object.fromEntries(e.target.value.split(",").map((p) => p.split("=").map((s) => s.trim())).filter((p) => p[0] && p[1])) } })} />
          </Field>
        )}
        {(OPTION_FIELDS[type] ?? []).map((o) => o.type === "bool" ? (
          <Switch key={o.key} checked={!!form.config[o.key]} onChange={(v) => setForm({ ...form, config: { ...form.config, [o.key]: v } })} label={o.label} />
        ) : (
          <Field key={o.key} label={o.label} hint={o.hint}>
            <Input value={String(form.config[o.key] ?? "")} onChange={(e) => setForm({ ...form, config: { ...form.config, [o.key]: e.target.value || undefined } })} />
          </Field>
        ))}
        <Switch checked={form.enabled} onChange={(v) => setForm({ ...form, enabled: v })} label="Enabled" />
      </div>
    </Dialog>
  );
}

function ModelsDialog({ provider, onClose }: { provider: Provider; onClose: () => void }) {
  const q = useQuery({
    queryKey: ["providers", provider.id, "models"],
    queryFn: () => api.get<{ models: string[]; error: string | null; configured: { model_name: string; input_price_per_mtok: number | null; output_price_per_mtok: number | null }[] }>(`/api/providers/${provider.id}/models`),
  });
  const [price, setPrice] = useState({ model_name: "", input: "", output: "" });
  const save = useAction(() => api.put(`/api/providers/${provider.id}/models`, {
    model_name: price.model_name, input_price_per_mtok: price.input === "" ? null : Number(price.input), output_price_per_mtok: price.output === "" ? null : Number(price.output),
  }), { invalidate: [["providers", provider.id, "models"]], success: "Pricing saved" });
  return (
    <Dialog open onClose={onClose} title={`${provider.name} — models`} description="Prices are used only to estimate cost. Check your provider's current pricing." wide>
      <QueryView query={q}>
        {(d) => (
          <div className="space-y-4 text-sm">
            {d.error && <Notice tone="warning">Could not list models: {d.error}</Notice>}
            <p>Available: {d.models.length ? d.models.join(", ") : "—"}</p>
            <Table>
              <THead><TR><TH>Model</TH><TH>Input $/MTok</TH><TH>Output $/MTok</TH></TR></THead>
              <TBody>{d.configured.map((c) => <TR key={c.model_name}><TD>{c.model_name}</TD><TD>{c.input_price_per_mtok ?? "—"}</TD><TD>{c.output_price_per_mtok ?? "—"}</TD></TR>)}</TBody>
            </Table>
            <div className="grid grid-cols-[1fr_120px_120px_auto] gap-2">
              <Input placeholder="Model" value={price.model_name} onChange={(e) => setPrice({ ...price, model_name: e.target.value })} />
              <Input placeholder="Input" type="number" value={price.input} onChange={(e) => setPrice({ ...price, input: e.target.value })} />
              <Input placeholder="Output" type="number" value={price.output} onChange={(e) => setPrice({ ...price, output: e.target.value })} />
              <Button onClick={() => save.mutate()} disabled={!price.model_name}>Save</Button>
            </div>
          </div>
        )}
      </QueryView>
    </Dialog>
  );
}

function ProviderRow({ p, isDefault, onEdit, onModels }: { p: Provider; isDefault: boolean; onEdit: () => void; onModels: () => void }) {
  const [result, setResult] = useState<ProviderTestResult | null>(null);
  const test = useAction(() => api.post<ProviderTestResult>(`/api/providers/${p.id}/test`), {
    invalidate: [["providers"]], onSuccess: setResult,
  });
  const makeDefault = useAction(() => api.post(`/api/providers/${p.id}/default`), { invalidate: [["providers"]], success: `${p.name} is now the default provider` });
  const del = useAction(() => api.delete(`/api/providers/${p.id}`), { invalidate: [["providers"]], success: "Provider deleted" });
  return (
    <Card data-testid={`provider-${p.provider_type}`}>
      <CardHeader
        title={<span className="flex flex-wrap items-center gap-2">{p.name} {isDefault && <Badge tone="accent"><Star className="h-3 w-3" /> Default</Badge>} {!p.enabled && <Badge>Disabled</Badge>} <StatusBadge status={p.status} /></span>}
        description={`${p.display_name}${p.base_url ? ` · ${p.base_url}` : ""}`}
        actions={<>
          <Button size="sm" variant="outline" onClick={() => test.mutate()} loading={test.isPending}><Zap className="h-3.5 w-3.5" /> Test</Button>
          <Button size="sm" variant="outline" onClick={onModels}>Models</Button>
          <Button size="sm" variant="outline" onClick={onEdit}>Edit</Button>
          {!isDefault && <Button size="sm" variant="ghost" onClick={() => makeDefault.mutate()}>Make default</Button>}
          <ConfirmButton size="icon" variant="ghost" aria-label="Delete provider" title={`Delete ${p.name}?`} confirmLabel="Delete" onConfirm={() => del.mutate()}><Trash2 className="h-4 w-4" /></ConfirmButton>
        </>}
      />
      <CardContent className="grid gap-3 text-sm md:grid-cols-4">
        <div><p className="text-xs text-muted-foreground">Default model</p>{p.default_model ?? "—"}</div>
        <div>
          <p className="text-xs text-muted-foreground">Credentials</p>
          <span className="inline-flex items-center gap-1"><KeyRound className="h-3.5 w-3.5" />
            {!p.requires_api_key ? "Not required" : p.has_credentials ? (p.credential_source === "stored" ? `Stored encrypted (${p.credential_hint})` : `From ${p.credential_source.replace("env:", "env ")}`) : <span className="text-destructive">Missing</span>}
          </span>
        </div>
        <div><p className="text-xs text-muted-foreground">Last checked</p>{formatDate(p.last_checked_at)}</div>
        <div><p className="text-xs text-muted-foreground">Capabilities</p>{Object.entries(p.capabilities).filter(([, v]) => v).map(([k]) => humanize(k)).join(", ")}</div>
        {(result || p.last_error) && (
          <Notice className="md:col-span-4" tone={result ? (result.ok ? "info" : "danger") : "danger"}>
            {result ? <>{result.ok ? "Connection OK" : "Connection failed"}: {result.message}{result.latency_ms !== null ? ` (${result.latency_ms} ms)` : ""}</> : p.last_error}
          </Notice>
        )}
        {p.provider_type === "mock" && <Notice className="md:col-span-4" tone="warning">The mock provider returns deterministic templates for demos and tests. It does not perform real AI work.</Notice>}
      </CardContent>
    </Card>
  );
}

export default function ProvidersPage() {
  const q = useProviders();
  const typesQ = useProviderTypes();
  const [editing, setEditing] = useState<Provider | "new" | null>(null);
  const [models, setModels] = useState<Provider | null>(null);
  return (
    <div>
      <PageHeader title="LLM providers" description="Configure model providers. API keys are encrypted at rest (or read from environment variables) and never sent to the browser or to agents."
        actions={<Button onClick={() => setEditing("new")} disabled={!typesQ.data}><Plus className="h-4 w-4" /> Add provider</Button>} />
      <QueryView query={q}>
        {(d) => <div className="space-y-4">{d.providers.map((p) => <ProviderRow key={p.id} p={p} isDefault={p.id === d.default_provider_id} onEdit={() => setEditing(p)} onModels={() => setModels(p)} />)}</div>}
      </QueryView>
      {editing && typesQ.data && <ProviderDialog provider={editing === "new" ? null : editing} types={typesQ.data} onClose={() => setEditing(null)} />}
      {models && <ModelsDialog provider={models} onClose={() => setModels(null)} />}
    </div>
  );
}
