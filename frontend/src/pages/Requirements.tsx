import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { Check, FileText, Pencil, Upload, Wand2, X } from "lucide-react";
import { api } from "@/lib/api";
import type { RequirementItem, RequirementVersion } from "@/lib/types";
import { useAction, useDocuments, useRequirementItems, useRequirementVersions } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { Prose } from "@/components/common/Text";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState, Notice } from "@/components/ui/feedback";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { cn, formatBytes, formatDate, humanize } from "@/lib/utils";

const CATEGORY_ORDER = [
  "functional", "non_functional", "business_rule", "security", "integration", "user_role", "data_entity",
  "frontend", "backend", "technical", "assumption", "dependency", "acceptance_criterion",
];
const CATEGORY_LABEL: Record<string, string> = {
  functional: "Functional requirements (FRD)", non_functional: "Non-functional requirements", business_rule: "Business rules",
  security: "Security requirements", integration: "Integrations", user_role: "User roles", data_entity: "Data entities",
  frontend: "Frontend requirements", backend: "Backend requirements", technical: "Technical requirements",
  assumption: "Assumptions", dependency: "Dependencies", acceptance_criterion: "Acceptance criteria",
};

function Documents({ projectId }: { projectId: string }) {
  const docsQ = useDocuments(projectId);
  const upload = useAction((f: File) => api.upload(`/api/projects/${projectId}/documents`, f), {
    invalidate: [["requirements"]], success: "Document uploaded and text extracted",
  });
  const analyze = useAction(() => api.post<{ mode: string }>(`/api/projects/${projectId}/requirements/analyze`, {}), {
    invalidate: [["tasks"], ["project"]], success: (r) => (r.mode === "change" ? "Change analysis started" : "Requirement analysis started"),
  });
  const [preview, setPreview] = useState<{ name: string; text: string } | null>(null);
  return (
    <Card>
      <CardHeader
        title="Documents"
        description="Uploaded requirement sources"
        actions={
          <>
            <label className="inline-flex">
              <input type="file" className="hidden" accept=".pdf,.docx,.txt,.md,.markdown" data-testid="doc-upload"
                onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = ""; }} />
              <span className="inline-flex h-8 cursor-pointer items-center gap-2 rounded-md border px-3 text-xs font-medium hover:bg-accent">
                <Upload className="h-3.5 w-3.5" /> {upload.isPending ? "Uploading…" : "Upload"}
              </span>
            </label>
            <Button size="sm" onClick={() => analyze.mutate()} loading={analyze.isPending}><Wand2 className="h-3.5 w-3.5" /> Analyze</Button>
          </>
        }
      />
      <CardContent className="space-y-2">
        <QueryView query={docsQ}>
          {(docs) => docs.length === 0 ? <p className="text-sm text-muted-foreground">No documents uploaded yet.</p> : (
            <>
              {docs.map((d) => (
                <div key={d.id} className="flex items-center justify-between gap-2 rounded border px-3 py-2 text-sm">
                  <button type="button" className="flex min-w-0 items-center gap-2 text-left hover:underline"
                    onClick={async () => setPreview({ name: d.filename, text: (await api.get<{ text: string }>(`/api/projects/${projectId}/documents/${d.id}/text`)).text })}>
                    <FileText className="h-4 w-4 shrink-0" /> <span className="truncate">{d.filename}</span>
                  </button>
                  <span className="shrink-0 text-xs text-muted-foreground">
                    {d.extraction_error ? <span className="text-destructive">{d.extraction_error}</span> : formatBytes(d.size_bytes)}
                    {d.analyzed_in_version_id ? " · analyzed" : " · not analyzed"}
                  </span>
                </div>
              ))}
            </>
          )}
        </QueryView>
      </CardContent>
      <Dialog open={!!preview} onClose={() => setPreview(null)} title={preview?.name ?? ""} wide>
        <pre className="whitespace-pre-wrap text-xs">{preview?.text}</pre>
      </Dialog>
    </Card>
  );
}

function ChangeSummary({ version }: { version: RequirementVersion }) {
  const cs = version.change_summary;
  if (!cs) return null;
  const section = (label: string, items: { code?: string; title?: string }[] | undefined, tone: "success" | "warning" | "danger") =>
    items && items.length > 0 ? (
      <div>
        <p className="mb-1 text-sm font-medium">{label} ({items.length})</p>
        <ul className="space-y-1">
          {items.map((i, k) => <li key={k} className="text-sm"><Badge tone={tone}>{i.code ?? "—"}</Badge> {i.title}</li>)}
        </ul>
      </div>
    ) : null;
  return (
    <Card>
      <CardHeader title="Change impact" description="Differences from the previously approved version and tasks that may need rework." />
      <CardContent className="grid gap-4 md:grid-cols-2">
        {section("Added", cs.added, "success")}
        {section("Modified", cs.modified, "warning")}
        {section("Removed", cs.removed, "danger")}
        {cs.impacted_tasks && cs.impacted_tasks.length > 0 && (
          <div>
            <p className="mb-1 text-sm font-medium">Impacted tasks ({cs.impacted_tasks.length})</p>
            <ul className="space-y-1 text-sm">
              {cs.impacted_tasks.map((t) => <li key={t.id}><span className="font-mono text-xs">{t.key}</span> {t.title} <StatusBadge status={t.status} /></li>)}
            </ul>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function EditItem({ projectId, item, onClose }: { projectId: string; item: RequirementItem; onClose: () => void }) {
  const [title, setTitle] = useState(item.title);
  const [description, setDescription] = useState(item.description);
  const [priority, setPriority] = useState(item.priority);
  const save = useAction(() => api.patch(`/api/projects/${projectId}/requirements/${item.id}`, { title, description, priority }), {
    invalidate: [["requirements"]], success: "Requirement updated", onSuccess: onClose,
  });
  return (
    <Dialog open onClose={onClose} title={`Edit ${item.code}`} footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={() => save.mutate()} loading={save.isPending}>Save</Button></>}>
      <div className="space-y-3">
        <Field label="Title"><Input value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
        <Field label="Description"><Textarea value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
        <Field label="Priority">
          <Select value={priority} onChange={(e) => setPriority(e.target.value)}>{["critical", "high", "medium", "low"].map((p) => <option key={p}>{p}</option>)}</Select>
        </Field>
      </div>
    </Dialog>
  );
}

function VersionDetail({ projectId, version }: { projectId: string; version: RequirementVersion }) {
  const itemsQ = useRequirementItems(projectId, version.id);
  const [comment, setComment] = useState("");
  const [editing, setEditing] = useState<RequirementItem | null>(null);
  const [filter, setFilter] = useState("");
  const decide = useAction((approved: boolean) =>
    api.post(`/api/projects/${projectId}/requirements/versions/${version.id}/approve`, { approved, comment: comment || null }), {
    invalidate: [["versions"], ["requirements"], ["actions"], ["project"], ["tasks"]],
    success: "Decision recorded",
  });
  const pending = version.status === "pending_approval";
  const analysis = version.analysis as {
    business_requirements?: { summary?: string; goals?: string[] };
    open_questions?: { question: string; priority?: string; answer?: string }[];
    clarifications?: { question: string; answer: string }[];
  };

  const grouped = useMemo(() => {
    const out: Record<string, RequirementItem[]> = {};
    for (const it of itemsQ.data ?? []) {
      if (filter && !`${it.code} ${it.title} ${it.description}`.toLowerCase().includes(filter.toLowerCase())) continue;
      (out[it.category] ??= []).push(it);
    }
    return out;
  }, [itemsQ.data, filter]);

  return (
    <div className="space-y-4">
      {pending && (
        <Card className="border-amber-500/40">
          <CardHeader title={`Version ${version.version_number} is waiting for your approval`}
            description="Nothing is planned or built from these requirements until you approve them. Rejecting re-runs the analysis with your comment." />
          <CardContent className="space-y-3">
            <Textarea placeholder="Comment (required context when rejecting)" value={comment} onChange={(e) => setComment(e.target.value)} />
            <div className="flex gap-2">
              <Button variant="success" onClick={() => decide.mutate(true)} loading={decide.isPending}><Check className="h-4 w-4" /> Approve</Button>
              <Button variant="destructive" onClick={() => decide.mutate(false)} disabled={!comment.trim()} loading={decide.isPending}><X className="h-4 w-4" /> Reject with comment</Button>
            </div>
          </CardContent>
        </Card>
      )}
      {version.review_comment && <Notice>Reviewer comment: {version.review_comment}</Notice>}
      <ChangeSummary version={version} />

      {analysis.business_requirements?.summary && (
        <Card>
          <CardHeader title="Business requirements (BRD)" />
          <CardContent>
            <Prose text={analysis.business_requirements.summary} />
            {analysis.business_requirements.goals && analysis.business_requirements.goals.length > 0 && (
              <ul className="ml-5 mt-2 list-disc text-sm">{analysis.business_requirements.goals.map((g, i) => <li key={i}>{g}</li>)}</ul>
            )}
          </CardContent>
        </Card>
      )}

      {(analysis.open_questions?.length ?? 0) > 0 && (
        <Card>
          <CardHeader title="Open questions" description="Ambiguities the agent found. Clarification requests appear in My actions." />
          <CardContent className="space-y-2 text-sm">
            {analysis.open_questions!.map((q, i) => (
              <div key={i} className="flex items-start gap-2"><StatusBadge status={q.priority ?? "medium"} /><span>{q.question}</span></div>
            ))}
          </CardContent>
        </Card>
      )}
      {(analysis.clarifications?.length ?? 0) > 0 && (
        <Card>
          <CardHeader title="Clarifications provided" />
          <CardContent className="space-y-2 text-sm">
            {analysis.clarifications!.map((c, i) => <div key={i}><p className="font-medium">{c.question}</p><p className="text-muted-foreground">{c.answer}</p></div>)}
          </CardContent>
        </Card>
      )}

      <Input placeholder="Filter requirements…" value={filter} onChange={(e) => setFilter(e.target.value)} className="max-w-sm" />
      <QueryView query={itemsQ}>
        {() => (
          <div className="space-y-4">
            {CATEGORY_ORDER.filter((c) => grouped[c]?.length).map((cat) => (
              <Card key={cat}>
                <CardHeader title={CATEGORY_LABEL[cat] ?? humanize(cat)} description={`${grouped[cat].length} item(s)`} />
                <CardContent className="divide-y p-0">
                  {grouped[cat].map((it) => (
                    <div key={it.id} className="flex items-start gap-3 px-4 py-2.5 text-sm">
                      <span className="w-20 shrink-0 font-mono text-xs text-muted-foreground">{it.code}</span>
                      <div className="min-w-0 flex-1">
                        <p className="font-medium">{it.title}</p>
                        {it.description && it.description !== it.title && <p className="text-muted-foreground">{it.description}</p>}
                        {it.source && <p className="text-xs text-muted-foreground">Source: {it.source}</p>}
                      </div>
                      {it.change_type && it.change_type !== "unchanged" && <StatusBadge status={it.change_type === "added" ? "completed" : it.change_type === "removed" ? "failed" : "pending"} className="capitalize" />}
                      <StatusBadge status={it.priority} />
                      {pending && <Button variant="ghost" size="icon" aria-label={`Edit ${it.code}`} onClick={() => setEditing(it)}><Pencil className="h-3.5 w-3.5" /></Button>}
                    </div>
                  ))}
                </CardContent>
              </Card>
            ))}
            {Object.keys(grouped).length === 0 && <EmptyState title="No requirement items" />}
          </div>
        )}
      </QueryView>
      {editing && <EditItem projectId={projectId} item={editing} onClose={() => setEditing(null)} />}
    </div>
  );
}

export default function RequirementsPage() {
  const { projectId = "" } = useParams();
  const versionsQ = useRequirementVersions(projectId);
  const [selected, setSelected] = useState<string | null>(null);
  const versions = versionsQ.data ?? [];
  useEffect(() => {
    if (!selected && versions.length) setSelected(versions[0].id);
  }, [versions, selected]);
  const current = versions.find((v) => v.id === selected) ?? versions[0];

  return (
    <div>
      <PageHeader title="Requirements" description="Structured requirements extracted by the Requirement Analysis Agent, versioned and approved by you." />
      <div className="grid gap-6 lg:grid-cols-[320px_minmax(0,1fr)]">
        <div className="space-y-4">
          <Documents projectId={projectId} />
          <Card>
            <CardHeader title="Versions" />
            <CardContent className="space-y-1.5">
              <QueryView query={versionsQ}>
                {(vs) => vs.length === 0 ? <p className="text-sm text-muted-foreground">No analysis yet.</p> : (
                  <>
                    {vs.map((v) => (
                      <button key={v.id} type="button" onClick={() => setSelected(v.id)}
                        className={cn("flex w-full items-center justify-between rounded border px-3 py-2 text-left text-sm hover:bg-accent/40", current?.id === v.id && "border-primary bg-primary/5")}>
                        <span>v{v.version_number} {v.change_summary ? <span className="text-xs text-muted-foreground">(change)</span> : null}<br /><span className="text-xs text-muted-foreground">{formatDate(v.created_at)}</span></span>
                        <StatusBadge status={v.status} />
                      </button>
                    ))}
                  </>
                )}
              </QueryView>
            </CardContent>
          </Card>
        </div>
        <div>{current ? <VersionDetail key={current.id} projectId={projectId} version={current} /> : <EmptyState title="No requirements yet" description="Upload documents and click Analyze." />}</div>
      </div>
    </div>
  );
}
