import { Link, useParams } from "react-router-dom";
import { Rocket } from "lucide-react";
import { api } from "@/lib/api";
import { useAction, useActions, useDeployments } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { Pre } from "@/components/common/Text";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, Notice } from "@/components/ui/feedback";
import { formatDate, humanize } from "@/lib/utils";
import { ActionCard } from "./MyActions";

export default function DeploymentPage() {
  const { projectId = "" } = useParams();
  const q = useDeployments(projectId);
  const actionsQ = useActions({ project_id: projectId, status: "pending" });
  const reRequest = useAction((id: string) => api.post(`/api/deployments/${id}/request-approval`), { invalidate: [["deployments"], ["actions"]], success: "Approval requested" });
  const pendingDeploy = (actionsQ.data ?? []).filter((a) => a.action_type === "deployment_approval");
  return (
    <div className="space-y-6">
      <PageHeader title="Deployment" description="The DevOps agent prepares deployment configuration. Nothing is deployed until you approve it." />
      {pendingDeploy.map((a) => <ActionCard key={a.id} action={a} />)}
      <QueryView query={q}>
        {(deps) => deps.length === 0 ? <EmptyState icon={<Rocket className="h-8 w-8" />} title="No deployment prepared yet" description="Deployment preparation starts after the development and review tasks are complete." /> : (
          <div className="space-y-4">
            {deps.map((d) => (
              <Card key={d.id}>
                <CardHeader title={<span className="flex items-center gap-2">Target: {humanize(d.target)} <StatusBadge status={d.status} /></span>}
                  description={`Prepared ${formatDate(d.created_at)}${d.approved_by ? ` · approved by ${d.approved_by} ${formatDate(d.approved_at)}` : ""}`}
                  actions={["failed", "rejected"].includes(d.status) && <Button size="sm" variant="outline" onClick={() => reRequest.mutate(d.id)}>Request approval again</Button>} />
                <CardContent className="space-y-3 text-sm">
                  {d.result && <Notice tone={d.status === "succeeded" ? "info" : d.status === "failed" ? "danger" : "info"}>{d.result}</Notice>}
                  <div className="grid gap-4 md:grid-cols-3">
                    <div><p className="mb-1 font-medium">Configuration files</p>{d.config_files.length ? <ul className="space-y-0.5">{d.config_files.map((f) => <li key={f}><Link className="font-mono text-xs underline" to={`../files`}>{f}</Link></li>)}</ul> : <p className="text-muted-foreground">—</p>}</div>
                    <div><p className="mb-1 font-medium">Environment requirements</p>{d.environment_requirements.length ? <ul className="ml-4 list-disc">{d.environment_requirements.map((r) => <li key={r}>{r}</li>)}</ul> : <p className="text-muted-foreground">—</p>}</div>
                    <div><p className="mb-1 font-medium">Readiness</p>{Object.entries(d.readiness).map(([k, v]) => <p key={k} className="flex justify-between gap-2"><span className="text-muted-foreground">{humanize(k)}</span><span>{String(v)}</span></p>)}</div>
                  </div>
                  {d.logs && <div><p className="mb-1 font-medium">Logs</p><Pre>{d.logs}</Pre></div>}
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </QueryView>
    </div>
  );
}
