import { useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { useSecurityFindings } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { Card, CardContent, StatCard } from "@/components/ui/card";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { EmptyState, Notice } from "@/components/ui/feedback";
import { Select } from "@/components/ui/input";
import { FindingRow } from "./Reviews";
import { humanize } from "@/lib/utils";

const SEVERITIES = ["critical", "high", "medium", "low", "info"];

export default function SecurityPage() {
  const { projectId = "" } = useParams();
  const q = useSecurityFindings(projectId);
  const [severity, setSeverity] = useState("");
  const [status, setStatus] = useState("open");
  const list = useMemo(() => (q.data ?? []).filter((f) => (!severity || f.severity === severity) && (!status || f.status === status)), [q.data, severity, status]);
  return (
    <div>
      <PageHeader title="Security review" description="Findings from the static scan (secrets, injection patterns, unsafe calls) and the Security Engineer Agent." />
      <Notice className="mb-4">
        Dependency vulnerability audits are not run automatically because they need network access. Run <code>pip-audit</code> or <code>npm audit</code> manually and record the results.
      </Notice>
      <QueryView query={q}>
        {(all) => (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-4 md:grid-cols-5">
              {SEVERITIES.map((s) => (
                <StatCard key={s} label={humanize(s)} value={all.filter((f) => f.severity === s && f.status === "open").length} hint="open" />
              ))}
            </div>
            <div className="flex gap-2">
              <Select className="w-40" value={severity} onChange={(e) => setSeverity(e.target.value)} aria-label="Severity">
                <option value="">All severities</option>{SEVERITIES.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
              </Select>
              <Select className="w-40" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
                <option value="">All statuses</option>{["open", "fixed", "accepted", "wont_fix"].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
              </Select>
            </div>
            {list.length === 0 ? <EmptyState title="No security findings match" /> : (
              <Card>
                <CardContent className="divide-y p-0">
                  {list.map((f) => (
                    <div key={f.id}>
                      <div className="flex gap-2 px-4 pt-3 text-xs"><Badge tone="accent">{humanize(f.category)}</Badge>{f.cwe && <Badge>{f.cwe}</Badge>}<StatusBadge status={f.status} /></div>
                      <FindingRow f={{ ...f, stage: "security_review" }} />
                    </div>
                  ))}
                </CardContent>
              </Card>
            )}
          </div>
        )}
      </QueryView>
    </div>
  );
}
