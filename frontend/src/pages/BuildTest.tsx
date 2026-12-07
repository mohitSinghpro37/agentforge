import { useState } from "react";
import { useParams } from "react-router-dom";
import type { CommandRun } from "@/lib/types";
import { useTestRuns } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { Pre } from "@/components/common/Text";
import { Card, CardContent, StatCard } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/feedback";
import { Tabs } from "@/components/ui/tabs";
import { formatDate } from "@/lib/utils";

function RunList({ runs }: { runs: CommandRun[] }) {
  if (runs.length === 0) return <EmptyState title="No runs yet" description="Builds and tests run during quality gates or when you approve an agent's command." />;
  return (
    <div className="space-y-2">
      {runs.map((r) => (
        <Card key={r.id}>
          <details>
            <summary className="flex cursor-pointer flex-wrap items-center gap-3 px-4 py-3 text-sm">
              <StatusBadge status={r.status} />
              <span className="font-medium">{r.name}</span>
              <span className="font-mono text-xs text-muted-foreground">$ {r.command}</span>
              <span className="text-xs text-muted-foreground">in {r.working_dir || "."}</span>
              <span className="ml-auto text-xs text-muted-foreground">
                {r.exit_code !== null ? `exit ${r.exit_code} · ` : ""}{r.duration_seconds !== null ? `${r.duration_seconds.toFixed(1)}s · ` : ""}{r.initiated_by} · {formatDate(r.created_at)}
              </span>
            </summary>
            <CardContent className="pt-0">
              {r.skip_reason && <p className="mb-2 text-sm text-muted-foreground">Skipped: {r.skip_reason}</p>}
              <Pre>{r.output}</Pre>
            </CardContent>
          </details>
        </Card>
      ))}
    </div>
  );
}

export default function BuildTestPage() {
  const { projectId = "" } = useParams();
  const q = useTestRuns(projectId);
  const [tab, setTab] = useState<"tests" | "builds">("tests");
  return (
    <div>
      <PageHeader title="Build & test results" description="Real command output from builds and test suites run in the project workspace (sandboxed, with timeouts and no network by default)." />
      <QueryView query={q}>
        {(d) => {
          const all = [...d.tests, ...d.builds];
          return (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
                <StatCard label="Test runs" value={d.tests.length} hint={`${d.tests.filter((t) => t.status === "passed").length} passed`} />
                <StatCard label="Builds" value={d.builds.length} hint={`${d.builds.filter((t) => t.status === "passed").length} passed`} />
                <StatCard label="Failed" value={all.filter((r) => r.status === "failed").length} />
                <StatCard label="Skipped" value={all.filter((r) => r.status === "skipped").length} hint="tooling or network unavailable" />
              </div>
              <Tabs value={tab} onChange={setTab} tabs={[{ value: "tests", label: "Tests", count: d.tests.length }, { value: "builds", label: "Builds", count: d.builds.length }]} />
              <RunList runs={tab === "tests" ? d.tests : d.builds} />
            </div>
          );
        }}
      </QueryView>
    </div>
  );
}
