import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import type { Finding, Review } from "@/lib/types";
import { useAction, useFindings, useReviews } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/input";
import { cn, formatDate, humanize, REVIEW_STAGES } from "@/lib/utils";

export function FindingRow({ f }: { f: Finding }) {
  const setStatus = useAction((status: string) => api.patch(`/api/findings/${f.id}?status=${status}`), {
    invalidate: [["findings"], ["security"]], success: "Finding updated",
  });
  return (
    <div className="space-y-1 px-4 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={f.severity} />
        <span className="font-medium">{f.title}</span>
        <Badge>{f.source}</Badge>
        {f.file_path && <span className="font-mono text-xs text-muted-foreground">{f.file_path}{f.line ? `:${f.line}` : ""}</span>}
        <Select className="ml-auto h-7 w-32 text-xs" value={f.status} onChange={(e) => setStatus.mutate(e.target.value)} aria-label="Finding status">
          {["open", "fixed", "accepted", "wont_fix"].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
        </Select>
      </div>
      {f.explanation && <p className="text-muted-foreground">{f.explanation}</p>}
      {f.suggested_fix && <p><span className="text-xs font-medium">Suggested fix:</span> {f.suggested_fix}</p>}
    </div>
  );
}

function ReviewDetail({ review }: { review: Review }) {
  const findingsQ = useFindings(review.id);
  const [comment, setComment] = useState("");
  const rerun = useAction(() => api.post("/api/reviews", { task_id: review.task_id }), { invalidate: [["reviews"], ["tasks"]], success: "Review queued" });
  const corrections = useAction(() => api.post(`/api/reviews/${review.id}/request-corrections?comment=${encodeURIComponent(comment)}`), {
    invalidate: [["reviews"], ["tasks"]], success: "Corrections requested",
  });
  const stageMap = Object.fromEntries(review.stages.map((s) => [s.stage, s]));
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title={<span className="flex items-center gap-2">{review.task_key} {review.task_title} <StatusBadge status={review.result ?? review.status} /></span>}
          description={`${formatDate(review.created_at)} · triggered by ${review.triggered_by} · ${review.reviewed_files.length} file(s)`}
          actions={review.task_id && <Button size="sm" variant="outline" onClick={() => rerun.mutate()} loading={rerun.isPending}><RefreshCw className="h-3.5 w-3.5" /> Re-run</Button>}
        />
        <CardContent className="space-y-3">
          <p className="text-sm">{review.summary}</p>
          <ol className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
            {REVIEW_STAGES.map((st, i) => {
              const s = stageMap[st];
              return (
                <li key={st} className={cn("rounded-md border p-2.5 text-sm", s?.status === "failed" || s?.status === "error" ? "border-red-500/40" : s?.status === "passed" ? "border-emerald-500/40" : "")}>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">{i + 1}. {humanize(st)}</span>
                    <StatusBadge status={s?.status ?? "pending"} />
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground">{s?.summary ?? "Not run yet"}</p>
                  {s && !s.required && <p className="mt-0.5 text-[11px] text-muted-foreground">Not a required gate</p>}
                </li>
              );
            })}
          </ol>
          {review.result === "passed" && review.task_id && (
            <div className="flex gap-2">
              <Input placeholder="Feedback for the developer agent" value={comment} onChange={(e) => setComment(e.target.value)} />
              <Button variant="outline" disabled={!comment.trim()} onClick={() => corrections.mutate()} loading={corrections.isPending}>Request corrections</Button>
            </div>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader title="Findings" />
        <CardContent className="divide-y p-0">
          <QueryView query={findingsQ}>
            {(fs) => fs.length === 0 ? <p className="p-4 text-sm text-muted-foreground">No findings.</p> : <>{fs.map((f) => <FindingRow key={f.id} f={f} />)}</>}
          </QueryView>
        </CardContent>
      </Card>
    </div>
  );
}

export default function ReviewsPage() {
  const { projectId = "" } = useParams();
  const q = useReviews(projectId);
  const [selected, setSelected] = useState<string | null>(null);
  useEffect(() => {
    if (!selected && q.data?.length) setSelected(q.data[0].id);
  }, [q.data, selected]);
  const current = q.data?.find((r) => r.id === selected);
  return (
    <div>
      <PageHeader title="Code review" description="Quality gates run on every code task: syntax, build, tests, code quality, security, architecture and acceptance criteria." />
      <QueryView query={q}>
        {(reviews) => reviews.length === 0 ? <EmptyState title="No reviews yet" description="Reviews start automatically when a developer agent finishes a code task." /> : (
          <div className="grid gap-6 lg:grid-cols-[320px_minmax(0,1fr)]">
            <div className="space-y-1.5">
              {reviews.map((r) => (
                <button key={r.id} type="button" onClick={() => setSelected(r.id)}
                  className={cn("w-full rounded-md border p-2.5 text-left text-sm hover:bg-accent/40", r.id === current?.id && "border-primary bg-primary/5")}>
                  <div className="flex items-center justify-between gap-2"><span className="font-mono text-xs">{r.task_key}</span><StatusBadge status={r.result ?? r.status} /></div>
                  <p className="truncate font-medium">{r.task_title}</p>
                  <p className="text-xs text-muted-foreground">{formatDate(r.created_at)}</p>
                </button>
              ))}
            </div>
            {current && <ReviewDetail review={current} />}
          </div>
        )}
      </QueryView>
    </div>
  );
}
