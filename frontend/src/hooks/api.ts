import { useMutation, useQuery, useQueryClient, type UseQueryOptions } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { toast } from "@/components/ui/toast";
import type {
  Agent, AgentMessage, AppSettings, AuditEntry, CommandRun, Dashboard, Decision, Deployment, Epic, Execution, FileContent,
  FileHistory, FileList, Finding, GitCommit, LogLine, Project, ProjectAgent, Provider, ProviderType, RequirementDocument,
  RequirementItem, RequirementVersion, Review, SecurityFinding, Task, TaskEvent, UserAction,
} from "@/lib/types";

type Opts<T> = Omit<UseQueryOptions<T, Error>, "queryKey" | "queryFn">;

function useGet<T>(key: unknown[], path: string, query?: Record<string, string | number | undefined>, opts?: Opts<T>) {
  return useQuery<T, Error>({ queryKey: [...key, query ?? {}], queryFn: () => api.get<T>(path, query), ...opts });
}

// --------------------------------------------------------------- queries
export const useDashboard = () => useGet<Dashboard>(["dashboard"], "/api/dashboard", undefined, { refetchInterval: 15000 });
export const useProjects = () => useGet<Project[]>(["projects"], "/api/projects");
export const useProject = (id: string) => useGet<Project>(["project", id], `/api/projects/${id}`, undefined, { enabled: !!id });
export const useEpics = (id: string) => useGet<Epic[]>(["epics", id], `/api/projects/${id}/epics`);
export const useTasks = (id: string) => useGet<Task[]>(["tasks", id], `/api/projects/${id}/tasks`, undefined, { enabled: !!id });
export const useMyTasks = () => useGet<Task[]>(["tasks", "mine"], "/api/tasks/mine");
export const useTaskHistory = (id: string) => useGet<TaskEvent[]>(["task", id, "history"], `/api/tasks/${id}/history`, undefined, { enabled: !!id });
export const useTaskExecutions = (id: string) => useGet<Execution[]>(["task", id, "executions"], `/api/tasks/${id}/executions`, undefined, { enabled: !!id });
export const useTaskFiles = (id: string) =>
  useGet<{ path: string; operation: string; version: number; created_at: string; git_commit: string | null }[]>(["task", id, "files"], `/api/tasks/${id}/files`, undefined, { enabled: !!id });
export const useTaskReviews = (id: string) => useGet<Review[]>(["reviews", "task", id], `/api/tasks/${id}/reviews`, undefined, { enabled: !!id });
export const useDocuments = (id: string) => useGet<RequirementDocument[]>(["requirements", id, "documents"], `/api/projects/${id}/documents`);
export const useRequirementVersions = (id: string) => useGet<RequirementVersion[]>(["versions", id], `/api/projects/${id}/requirements/versions`);
export const useRequirementItems = (id: string, versionId?: string) =>
  useGet<RequirementItem[]>(["requirements", id, versionId ?? "current"],
    versionId ? `/api/projects/${id}/requirements/versions/${versionId}/items` : `/api/projects/${id}/requirements`);
export const useAgents = (projectId?: string) => useGet<Agent[]>(["agents"], "/api/agents", projectId ? { project_id: projectId } : undefined);
export const useAgent = (id: string) => useGet<Agent>(["agents", id], `/api/agents/${id}`, undefined, { enabled: !!id });
export const useAgentExecutions = (id: string) => useGet<Execution[]>(["executions", "agent", id], `/api/agents/${id}/executions`);
export const useProjectAgents = (id: string) => useGet<ProjectAgent[]>(["project", id, "agents"], `/api/projects/${id}/agents`);
export const useProviders = () => useGet<{ default_provider_id: string | null; providers: Provider[] }>(["providers"], "/api/providers");
export const useProviderTypes = () => useGet<ProviderType[]>(["providers", "types"], "/api/providers/types", undefined, { staleTime: Infinity });
export const useActions = (params: { project_id?: string; status?: string } = {}) =>
  useGet<UserAction[]>(["actions"], "/api/actions", params);
export const useMessages = (params: { project_id?: string; agent_id?: string; message_type?: string; task_id?: string }) =>
  useGet<AgentMessage[]>(["messages"], "/api/messages", params);
export const useExecutions = (params: { project_id?: string; agent_id?: string; status?: string; q?: string }) =>
  useGet<Execution[]>(["executions"], "/api/executions", params);
export const useExecution = (id: string | null) =>
  useGet<Execution>(["executions", id], `/api/executions/${id}`, undefined, { enabled: !!id });
export const useLogs = (params: { project_id?: string; q?: string; level?: string }) => useGet<LogLine[]>(["logs"], "/api/logs", params);
export const useDecisions = (id: string) => useGet<Decision[]>(["decisions", id], `/api/projects/${id}/decisions`);
export const useFiles = (id: string) => useGet<FileList>(["files", id], `/api/projects/${id}/files`);
export const useFileContent = (id: string, path: string | null) =>
  useGet<FileContent>(["files", id, "content", path], `/api/projects/${id}/files/content`, { path: path ?? "" }, { enabled: !!path });
export const useFileHistory = (id: string, path: string | null) =>
  useGet<FileHistory>(["files", id, "history", path], `/api/projects/${id}/files/history`, { path: path ?? "" }, { enabled: !!path });
export const useGitLog = (id: string) => useGet<GitCommit[]>(["files", id, "git"], `/api/projects/${id}/files/git-log`);
export const useReviews = (id: string) => useGet<Review[]>(["reviews", id], `/api/projects/${id}/reviews`);
export const useFindings = (reviewId: string | null) =>
  useGet<Finding[]>(["findings", reviewId], `/api/reviews/${reviewId}/findings`, undefined, { enabled: !!reviewId });
export const useSecurityFindings = (id: string) => useGet<SecurityFinding[]>(["security", id], `/api/projects/${id}/security-findings`);
export const useTestRuns = (id: string) => useGet<{ tests: CommandRun[]; builds: CommandRun[] }>(["test-runs", id], `/api/projects/${id}/test-runs`);
export const useDeployments = (id: string) => useGet<Deployment[]>(["deployments", id], `/api/projects/${id}/deployments`);
export const useAudit = (id: string) => useGet<AuditEntry[]>(["project", id, "audit"], `/api/projects/${id}/audit`);
export const useSettings = () => useGet<AppSettings>(["settings"], "/api/settings");

// --------------------------------------------------------------- mutations
/**
 * Generic mutation: runs `fn`, shows a toast, and invalidates the given query-key prefixes.
 * Errors from the API are surfaced to the user instead of being swallowed.
 */
export function useAction<TVars = void, TRes = unknown>(
  fn: (vars: TVars) => Promise<TRes>,
  { invalidate = [], success, onSuccess }: { invalidate?: string[][]; success?: string | ((r: TRes) => string); onSuccess?: (r: TRes) => void } = {},
) {
  const qc = useQueryClient();
  return useMutation<TRes, Error, TVars>({
    mutationFn: fn,
    onSuccess: (res) => {
      for (const key of invalidate) void qc.invalidateQueries({ queryKey: key });
      if (success) toast.success(typeof success === "function" ? success(res) : success);
      onSuccess?.(res);
    },
    onError: (e) => toast.error(e),
  });
}
