import { Link } from "react-router-dom";
import { FolderGit2, Plus } from "lucide-react";
import { useProjects } from "@/hooks/api";
import { PageHeader } from "@/components/common/PageHeader";
import { QueryView } from "@/components/common/QueryView";
import { Card } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { EmptyState, Progress } from "@/components/ui/feedback";
import { formatDate, humanize } from "@/lib/utils";

export default function ProjectsPage() {
  const query = useProjects();
  return (
    <div>
      <PageHeader
        title="Projects"
        description="Every project has its own workspace, requirements, tasks and agents."
        actions={<Link to="/projects/new" className={buttonVariants()}><Plus className="h-4 w-4" /> New project</Link>}
      />
      <QueryView query={query}>
        {(projects) =>
          projects.length === 0 ? (
            <EmptyState
              icon={<FolderGit2 className="h-8 w-8" />}
              title="No projects yet"
              description="Create a project and upload requirement documents to get started."
              action={<Link to="/projects/new" className={buttonVariants()}>Create project</Link>}
            />
          ) : (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {projects.map((p) => (
                <Link key={p.id} to={`/projects/${p.id}`}>
                  <Card className="h-full p-4 transition-shadow hover:shadow-md">
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="font-semibold">{p.name}</h3>
                      <StatusBadge status={p.status} />
                    </div>
                    <p className="mt-1 line-clamp-2 text-sm text-muted-foreground">{p.description || "No description"}</p>
                    <div className="mt-3 flex flex-wrap gap-1.5 text-xs text-muted-foreground">
                      {Object.entries(p.tech_stack).filter(([, v]) => v).map(([k, v]) => (
                        <span key={k} className="rounded bg-muted px-1.5 py-0.5">{v}</span>
                      ))}
                    </div>
                    <div className="mt-4 flex items-center gap-3">
                      <Progress value={p.progress} />
                      <span className="text-xs tabular-nums text-muted-foreground">{p.progress}%</span>
                    </div>
                    <div className="mt-2 flex justify-between text-xs text-muted-foreground">
                      <span>Phase: {humanize(p.phase)}</span>
                      <span>{p.pending_actions > 0 ? `${p.pending_actions} pending action(s)` : formatDate(p.updated_at, false)}</span>
                    </div>
                  </Card>
                </Link>
              ))}
            </div>
          )
        }
      </QueryView>
    </div>
  );
}
