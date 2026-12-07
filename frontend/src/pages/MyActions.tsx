import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Check, X } from "lucide-react";
import { api } from "@/lib/api";
import type { UserAction } from "@/lib/types";
import { useAction, useActions } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { Prose } from "@/components/common/Text";
import { Card, CardContent } from "@/components/ui/card";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/feedback";
import { Select, Textarea } from "@/components/ui/input";
import { Tabs } from "@/components/ui/tabs";
import { APPROVAL_ACTION_TYPES, cn, formatDate, humanize } from "@/lib/utils";

const INVALIDATE = [["actions"], ["project"], ["projects"], ["tasks"], ["versions"], ["requirements"], ["deployments"], ["dashboard"], ["files"]];

export function ActionCard({ action, highlighted }: { action: UserAction; highlighted?: boolean }) {
  const [text, setText] = useState("");
  const [option, setOption] = useState(action.options[0] ?? "");
  const isApproval = APPROVAL_ACTION_TYPES.has(action.action_type);
  const pending = action.status === "pending";
  const respond = useAction((body: { decision?: string; response?: string; data?: Record<string, unknown> }) =>
    api.post(`/api/actions/${action.id}/respond`, body), { invalidate: INVALIDATE, success: "Response recorded" });

  const isDeployment = action.action_type === "deployment_approval";
  const payload = action.payload as { command?: string[]; path?: string; purpose?: string; diff?: string };
  const data = isDeployment ? { target: option || "local" } : option ? { option } : {};

  return (
    <Card className={cn(highlighted && "ring-2 ring-primary")} data-testid={`action-${action.id}`}>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="font-semibold">{action.title}</p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {action.project_name && <Link to={`/projects/${action.project_id}`} className="underline">{action.project_name}</Link>}
              {action.task_key && <> · {action.task_key}</>} · requested by {action.requested_by} · {formatDate(action.created_at)}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Badge tone="accent">{humanize(action.action_type)}</Badge>
            <StatusBadge status={action.priority} />
            <StatusBadge status={action.status} />
          </div>
        </div>
        <Prose text={action.description} />
        {payload.command && (
          <div className="rounded-md bg-muted p-2 font-mono text-xs">$ {payload.command.join(" ")}</div>
        )}
        {payload.path && <p className="text-sm">File: <span className="font-mono text-xs">{payload.path}</span></p>}
        {action.response && <p className="text-sm"><span className="text-muted-foreground">Your response:</span> {action.response}</p>}
        {pending && (
          <div className="space-y-2">
            {action.options.length > 0 && (
              <Select value={option} onChange={(e) => setOption(e.target.value)} aria-label="Option" className="max-w-sm">
                {action.options.map((o) => <option key={o} value={o}>{humanize(o)}</option>)}
              </Select>
            )}
            <Textarea placeholder={isApproval ? "Optional comment" : "Your answer"} value={text} onChange={(e) => setText(e.target.value)} aria-label="Response" />
            <div className="flex flex-wrap gap-2">
              {isApproval ? (
                <>
                  <Button variant="success" loading={respond.isPending} onClick={() => respond.mutate({ decision: "approved", response: text || option || undefined, data })}>
                    <Check className="h-4 w-4" /> Approve
                  </Button>
                  <Button variant="destructive" loading={respond.isPending} onClick={() => respond.mutate({ decision: "rejected", response: text || undefined })}>
                    <X className="h-4 w-4" /> Reject
                  </Button>
                </>
              ) : (
                <Button loading={respond.isPending} disabled={!text.trim() && !option} onClick={() => respond.mutate({ decision: "done", response: text || option, data })}>
                  Submit response
                </Button>
              )}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export default function MyActionsPage() {
  const [params] = useSearchParams();
  const [status, setStatus] = useState<"pending" | "all">("pending");
  const [type, setType] = useState("");
  const q = useActions({ status });
  const highlighted = params.get("id");
  const list = useMemo(() => (q.data ?? []).filter((a) => !type || a.action_type === type), [q.data, type]);
  const types = useMemo(() => [...new Set((q.data ?? []).map((a) => a.action_type))], [q.data]);
  return (
    <div>
      <PageHeader title="My actions" description="Everything only you can do: approvals, answers to agent questions, decisions and escalations. Agents never approve on your behalf." />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Tabs value={status} onChange={setStatus} tabs={[{ value: "pending", label: "Pending" }, { value: "all", label: "All" }]} />
        <Select className="w-60" value={type} onChange={(e) => setType(e.target.value)} aria-label="Filter by type">
          <option value="">All types</option>
          {types.map((t) => <option key={t} value={t}>{humanize(t)}</option>)}
        </Select>
      </div>
      <QueryView query={q}>
        {() => list.length === 0 ? <EmptyState title="Nothing waiting for you" description="Agents will add items here when they need a decision or information." /> : (
          <div className="space-y-4">{list.map((a) => <ActionCard key={a.id} action={a} highlighted={a.id === highlighted} />)}</div>
        )}
      </QueryView>
    </div>
  );
}
