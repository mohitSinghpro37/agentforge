import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { CheckCircle2, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import type { Project } from "@/lib/types";
import { useAction, useSettings } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Switch } from "@/components/ui/input";
import { Notice } from "@/components/ui/feedback";
import { useAppStore } from "@/store/app";
import { humanize } from "@/lib/utils";

const NUMERIC = ["max_iterations", "max_retries", "task_token_budget", "project_token_budget", "execution_timeout_seconds", "max_parallel_tasks", "max_consultation_depth", "max_messages_per_task"];
const BOOLEAN = ["auto_run", "require_review", "require_deployment", "git_enabled"];

function DefaultsForm({ stored }: { stored: Record<string, unknown> }) {
  const [values, setValues] = useState<Record<string, unknown>>(stored);
  useEffect(() => setValues(stored), [stored]);
  const save = useAction(() => api.put("/api/settings/default_project_settings", values), { invalidate: [["settings"]], success: "Defaults saved" });
  return (
    <Card>
      <CardHeader title="Defaults for new projects" description="Override the built-in defaults. Empty fields use the built-in value." />
      <CardContent className="space-y-4">
        <div className="grid gap-4 md:grid-cols-4">
          {NUMERIC.map((k) => (
            <Field key={k} label={humanize(k)}>
              <Input type="number" min={0} value={values[k] === undefined ? "" : String(values[k])}
                onChange={(e) => { const v = { ...values }; if (e.target.value === "") delete v[k]; else v[k] = Number(e.target.value); setValues(v); }} />
            </Field>
          ))}
          <Field label="Block review on severity ≥">
            <Select value={String(values.block_on_severity ?? "")} onChange={(e) => { const v = { ...values }; if (!e.target.value) delete v.block_on_severity; else v.block_on_severity = e.target.value; setValues(v); }}>
              <option value="">Built-in (high)</option>{["critical", "high", "medium", "low"].map((s) => <option key={s}>{s}</option>)}
            </Select>
          </Field>
        </div>
        <div className="flex flex-wrap gap-6">
          {BOOLEAN.map((k) => <Switch key={k} checked={values[k] === undefined ? true : !!values[k]} onChange={(b) => setValues({ ...values, [k]: b })} label={humanize(k)} />)}
        </div>
        <Button onClick={() => save.mutate()} loading={save.isPending}>Save defaults</Button>
      </CardContent>
    </Card>
  );
}

export default function SettingsPage() {
  const q = useSettings();
  const navigate = useNavigate();
  const { theme, setTheme } = useAppStore();
  const sample = useAction(() => api.post<Project>("/api/settings/sample-project"), {
    invalidate: [["projects"], ["dashboard"]], success: "Sample project created", onSuccess: (p) => navigate(`/projects/${p.id}`),
  });
  return (
    <div className="space-y-6">
      <PageHeader title="Application settings" description="Server settings are configured through environment variables (AGENTFORGE_*) and shown here read-only." />
      <QueryView query={q}>
        {(s) => (
          <>
            <div className="grid gap-6 lg:grid-cols-2">
              <Card>
                <CardHeader title="Server" />
                <CardContent className="space-y-1 text-sm">
                  {Object.entries(s.app).map(([k, v]) => (
                    <div key={k} className="flex justify-between gap-4"><span className="text-muted-foreground">{humanize(k)}</span><span className="break-all text-right font-mono text-xs">{Array.isArray(v) ? v.join(", ") || "—" : String(v)}</span></div>
                  ))}
                  {s.app.host !== "127.0.0.1" && s.app.host !== "localhost" && (
                    <Notice tone="warning" className="mt-2">The backend is bound to {String(s.app.host)}. AgentForge has no user authentication; only bind to non-local interfaces on trusted networks.</Notice>
                  )}
                </CardContent>
              </Card>
              <Card>
                <CardHeader title="Environment" description="Tools detected on this machine. Missing tools make the related quality gates report 'skipped'." />
                <CardContent className="space-y-1 text-sm">
                  <div className="flex justify-between"><span className="text-muted-foreground">Python</span><span>{s.environment.python}</span></div>
                  <div className="flex justify-between gap-4"><span className="text-muted-foreground">Platform</span><span className="truncate">{s.environment.platform}</span></div>
                  <div className="mt-2 grid grid-cols-3 gap-2">
                    {Object.entries(s.environment.tools).map(([t, ok]) => (
                      <span key={t} className="inline-flex items-center gap-1.5">{ok ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <XCircle className="h-4 w-4 text-muted-foreground" />}{t}</span>
                    ))}
                  </div>
                </CardContent>
              </Card>
            </div>
            <DefaultsForm stored={(s.stored.default_project_settings as Record<string, unknown>) ?? {}} />
          </>
        )}
      </QueryView>
      <Card>
        <CardHeader title="Interface" />
        <CardContent><Switch checked={theme === "dark"} onChange={(d) => setTheme(d ? "dark" : "light")} label="Dark mode" /></CardContent>
      </Card>
      <Card>
        <CardHeader title="Sample project" description="Creates a demo project with a requirements document, configured for the mock provider." />
        <CardContent><Button variant="outline" onClick={() => sample.mutate()} loading={sample.isPending}>Create sample project</Button></CardContent>
      </Card>
    </div>
  );
}
