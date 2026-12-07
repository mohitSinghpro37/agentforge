import { useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { Send } from "lucide-react";
import { api } from "@/lib/api";
import { useAction, useAgents, useMessages } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/feedback";
import { Input, Select, Textarea } from "@/components/ui/input";
import { cn, formatDate, humanize, MESSAGE_TYPES, type Tone } from "@/lib/utils";

const TYPE_TONE: Record<string, Tone> = {
  information: "neutral", question: "info", decision: "accent", task_assignment: "info", review_feedback: "warning",
  blocker: "danger", escalation: "danger", approval_request: "warning",
};

export default function CommunicationPage() {
  const { projectId = "" } = useParams();
  const [filters, setFilters] = useState({ agent_id: "", message_type: "", q: "" });
  const agentsQ = useAgents(projectId);
  const q = useMessages({ project_id: projectId, agent_id: filters.agent_id || undefined, message_type: filters.message_type || undefined });
  const [draft, setDraft] = useState({ to: "all", message_type: "information", content: "" });
  const post = useAction(() => api.post(`/api/projects/${projectId}/messages`, draft), {
    invalidate: [["messages"]], success: "Message posted", onSuccess: () => setDraft({ ...draft, content: "" }),
  });
  const messages = useMemo(() => [...(q.data ?? [])]
    .filter((m) => !filters.q || m.content.toLowerCase().includes(filters.q.toLowerCase()))
    .sort((a, b) => a.created_at.localeCompare(b.created_at)), [q.data, filters.q]);

  return (
    <div>
      <PageHeader title="Agent communication" description="Persistent conversation between agents (and you): questions, decisions, review feedback, blockers and escalations." />
      <div className="mb-4 flex flex-wrap gap-2">
        <Select className="w-56" value={filters.agent_id} onChange={(e) => setFilters({ ...filters, agent_id: e.target.value })} aria-label="Filter by agent">
          <option value="">All agents</option>
          {(agentsQ.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </Select>
        <Select className="w-52" value={filters.message_type} onChange={(e) => setFilters({ ...filters, message_type: e.target.value })} aria-label="Filter by type">
          <option value="">All message types</option>
          {MESSAGE_TYPES.map((t) => <option key={t} value={t}>{humanize(t)}</option>)}
        </Select>
        <Input className="w-64" placeholder="Search messages…" value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} />
      </div>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <Card>
          <CardContent className="space-y-3">
            <QueryView query={q}>
              {() => messages.length === 0 ? <EmptyState title="No messages" description="Agents post here when they share decisions, ask each other questions or raise blockers." /> : (
                <>
                  {messages.map((m) => (
                    <div key={m.id} className={cn("rounded-lg border p-3", m.sender_type === "user" && "border-primary/40 bg-primary/5")}>
                      <div className="flex flex-wrap items-center gap-2 text-sm">
                        <span className="font-semibold">{m.sender_name}</span>
                        <span className="text-muted-foreground">→ {m.recipient_name}</span>
                        <Badge tone={TYPE_TONE[m.message_type] ?? "neutral"}>{humanize(m.message_type)}</Badge>
                        {m.task_key && <span className="font-mono text-xs text-muted-foreground">{m.task_key}</span>}
                        <span className="ml-auto text-xs text-muted-foreground">{formatDate(m.created_at)}</span>
                      </div>
                      <p className="mt-1.5 whitespace-pre-wrap text-sm">{m.content}</p>
                    </div>
                  ))}
                </>
              )}
            </QueryView>
          </CardContent>
        </Card>
        <Card className="h-fit">
          <CardHeader title="Post a message" description="Guidance you post is included in the recipient's next execution context." />
          <CardContent className="space-y-2">
            <Select value={draft.to} onChange={(e) => setDraft({ ...draft, to: e.target.value })} aria-label="Recipient">
              <option value="all">All agents</option>
              {(agentsQ.data ?? []).filter((a) => a.enabled).map((a) => <option key={a.id} value={a.slug}>{a.name}</option>)}
            </Select>
            <Select value={draft.message_type} onChange={(e) => setDraft({ ...draft, message_type: e.target.value })} aria-label="Message type">
              {["information", "decision", "review_feedback"].map((t) => <option key={t} value={t}>{humanize(t)}</option>)}
            </Select>
            <Textarea value={draft.content} onChange={(e) => setDraft({ ...draft, content: e.target.value })} placeholder="Message" />
            <Button className="w-full" onClick={() => post.mutate()} loading={post.isPending} disabled={!draft.content.trim()}><Send className="h-4 w-4" /> Send</Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
