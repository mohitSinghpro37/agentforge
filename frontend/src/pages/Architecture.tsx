import { useParams } from "react-router-dom";
import { api, ApiError } from "@/lib/api";
import { useAction, useDecisions, useFileContent, useProject } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { Prose } from "@/components/common/Text";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, Spinner } from "@/components/ui/feedback";
import { formatDate, humanize } from "@/lib/utils";

function ArchitectureDoc({ projectId, path, title }: { projectId: string; path: string; title: string }) {
  const q = useFileContent(projectId, path);
  if (q.isPending) return <Spinner />;
  if (q.isError) {
    if (q.error instanceof ApiError && q.error.status === 404) {
      return <EmptyState title={`${path} has not been written yet`} description="The Solution Architect / Database Architect agents produce it during the design phases." />;
    }
    return <ErrorState error={q.error} />;
  }
  return (
    <Card>
      <CardHeader title={title} description={path} />
      <CardContent><Prose text={q.data.content} /></CardContent>
    </Card>
  );
}

export default function ArchitecturePage() {
  const { projectId = "" } = useParams();
  const projectQ = useProject(projectId);
  const decisionsQ = useDecisions(projectId);
  const setStatus = useAction(({ id, status }: { id: string; status: string }) => api.patch(`/api/decisions/${id}?status=${status}`), {
    invalidate: [["decisions"]], success: "Decision updated",
  });
  return (
    <div className="space-y-6">
      <PageHeader title="Architecture" description="Architecture decisions recorded by agents, and the design documents in the workspace." />
      {projectQ.data && (
        <Card>
          <CardHeader title="Selected technology stack" />
          <CardContent className="grid gap-2 text-sm sm:grid-cols-4">
            {Object.entries(projectQ.data.tech_stack).filter(([, v]) => v).map(([k, v]) => (
              <div key={k}><p className="text-xs text-muted-foreground">{humanize(k)}</p><p className="font-medium">{v}</p></div>
            ))}
          </CardContent>
        </Card>
      )}
      <Card>
        <CardHeader title="Architecture decision records" />
        <CardContent className="space-y-4">
          <QueryView query={decisionsQ}>
            {(ds) => ds.length === 0 ? <p className="text-sm text-muted-foreground">No decisions recorded yet.</p> : (
              <>
                {ds.map((d) => (
                  <div key={d.id} className="rounded-md border p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="font-medium"><span className="font-mono text-xs text-muted-foreground">{d.key}</span> {d.title}</p>
                      <div className="flex items-center gap-2">
                        <StatusBadge status={d.status} />
                        {d.status !== "accepted" && <Button size="sm" variant="outline" onClick={() => setStatus.mutate({ id: d.id, status: "accepted" })}>Accept</Button>}
                        {d.status !== "superseded" && <Button size="sm" variant="ghost" onClick={() => setStatus.mutate({ id: d.id, status: "superseded" })}>Supersede</Button>}
                      </div>
                    </div>
                    <dl className="mt-2 grid gap-2 text-sm md:grid-cols-3">
                      <div><dt className="text-xs text-muted-foreground">Context</dt><dd>{d.context || "—"}</dd></div>
                      <div><dt className="text-xs text-muted-foreground">Decision</dt><dd>{d.decision}</dd></div>
                      <div><dt className="text-xs text-muted-foreground">Consequences</dt><dd>{d.consequences || "—"}</dd></div>
                    </dl>
                    <p className="mt-1 text-xs text-muted-foreground">{formatDate(d.created_at)}</p>
                  </div>
                ))}
              </>
            )}
          </QueryView>
        </CardContent>
      </Card>
      <ArchitectureDoc projectId={projectId} path="docs/architecture.md" title="Architecture document" />
      <ArchitectureDoc projectId={projectId} path="docs/database.md" title="Database design" />
    </div>
  );
}
