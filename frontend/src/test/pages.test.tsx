import { describe, expect, it, beforeEach, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import DashboardPage from "@/pages/Dashboard";
import CreateProjectPage from "@/pages/CreateProject";
import AgentsPage from "@/pages/Agents";
import TasksPage from "@/pages/Tasks";
import MyActionsPage from "@/pages/MyActions";
import RequirementsPage from "@/pages/Requirements";
import ProvidersPage from "@/pages/Providers";
import { mockApi, renderAt } from "./utils";
import { action, agent, dashboard, provider, task } from "./fixtures";

beforeEach(() => {
  vi.unstubAllGlobals();
});

describe("Dashboard", () => {
  it("renders figures from the API, not hardcoded values", async () => {
    mockApi({ "GET /api/dashboard": dashboard });
    renderAt(<DashboardPage />);
    expect(await screen.findByText("Billing Portal")).toBeInTheDocument();
    expect(screen.getByText("Backend Developer Agent")).toBeInTheDocument();
    expect(screen.getByText("1 active · 2 completed")).toBeInTheDocument();
    expect(screen.getByText("42%")).toBeInTheDocument();
  });

  it("shows an error state with retry when the backend fails", async () => {
    mockApi({ "GET /api/dashboard": () => new Response(JSON.stringify({ detail: "database locked" }), { status: 500 }) });
    renderAt(<DashboardPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("database locked");
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });
});

describe("Create project", () => {
  it("creates the project, uploads documents and starts analysis", async () => {
    const { calls } = mockApi({
      "GET /api/agents": [agent(), agent({ id: "a2", slug: "code_reviewer", name: "Code Reviewer Agent" })],
      "GET /api/providers": { default_provider_id: "pr1", providers: [provider()] },
      "POST /api/projects": { id: "p9", name: "Shop" },
      "POST /api/projects/:id/documents": { id: "d1" },
      "POST /api/projects/:id/start": { id: "p9" },
    });
    renderAt(<CreateProjectPage />);
    const user = userEvent.setup();
    await screen.findByText("Code Reviewer Agent");
    await user.type(screen.getByPlaceholderText("Customer portal"), "Shop");
    await user.selectOptions(screen.getByLabelText("backend"), "Java / Spring Boot");
    await user.click(screen.getByLabelText("Code Reviewer Agent")); // deselect
    const file = new File(["# Reqs\n- Users must log in."], "reqs.md", { type: "text/markdown" });
    await user.upload(screen.getByTestId("file-input"), file);
    await user.click(screen.getByRole("button", { name: "Create project" }));

    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/start"))).toBe(true));
    const create = calls.find((c) => c.method === "POST" && c.url === "/api/projects")!;
    const body = create.body as { name: string; tech_stack: { backend: string }; agent_ids: string[] };
    expect(body.name).toBe("Shop");
    expect(body.tech_stack.backend).toBe("Java / Spring Boot");
    expect(body.agent_ids).toEqual(["a1"]);
    expect(calls.some((c) => c.url === "/api/projects/p9/documents" && c.body instanceof FormData)).toBe(true);
  });
});

describe("Agent management", () => {
  it("disables an agent through the API", async () => {
    const { calls } = mockApi({
      "GET /api/agents": [agent()],
      "POST /api/agents/:id/disable": agent({ enabled: false }),
    });
    renderAt(<AgentsPage />);
    const card = await screen.findByTestId("agent-backend_developer");
    await userEvent.click(within(card).getByRole("switch"));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/agents/a1/disable")).toBe(true));
  });

  it("does not offer deletion for built-in agents", async () => {
    mockApi({ "GET /api/agents": [agent(), agent({ id: "c1", slug: "perf", name: "Perf Agent", is_builtin: false })] });
    renderAt(<AgentsPage />);
    const builtin = await screen.findByTestId("agent-backend_developer");
    expect(within(builtin).queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
    expect(within(screen.getByTestId("agent-perf")).getByRole("button", { name: "Delete" })).toBeInTheDocument();
  });
});

describe("Task management", () => {
  const routes = {
    "GET /api/projects/:id/tasks": [task(), task({ id: "t2", key: "T-002", title: "Design schema", status: "completed", task_type: "database" })],
    "GET /api/agents": [agent()],
    "GET /api/tasks/:id/history": [],
    "GET /api/tasks/:id/executions": [],
    "GET /api/tasks/:id/files": [],
    "GET /api/tasks/:id/reviews": [],
  };

  it("shows tasks in kanban columns and moves them by drag and drop", async () => {
    const { calls } = mockApi({ ...routes, "POST /api/tasks/:id/status": task({ status: "blocked" }) });
    renderAt(<TasksPage />, { route: "/projects/p1/tasks", path: "/projects/:projectId/tasks" });
    const card = await screen.findByTestId("task-card-T-001");
    expect(within(screen.getByTestId("column-ready")).getByText("Build login API")).toBeInTheDocument();
    expect(within(screen.getByTestId("column-completed")).getByText("Design schema")).toBeInTheDocument();
    const data = new Map<string, string>();
    const dataTransfer = { setData: (k: string, v: string) => data.set(k, v), getData: (k: string) => data.get(k) ?? "" };
    fireEvent.dragStart(card, { dataTransfer });
    fireEvent.drop(screen.getByTestId("column-blocked"), { dataTransfer });
    await waitFor(() => expect(calls.find((c) => c.method === "POST" && c.url === "/api/tasks/t1/status")?.body).toEqual({ status: "blocked" }));
  });

  it("opens task details and runs the task", async () => {
    const { calls } = mockApi({ ...routes, "POST /api/tasks/:id/run": { id: "e1" } });
    renderAt(<TasksPage />, { route: "/projects/p1/tasks?task=t1", path: "/projects/:projectId/tasks" });
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Returns a token")).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: /Run now/ }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/tasks/t1/run")).toBe(true));
  });
});

describe("My actions", () => {
  it("sends an explicit approval decision", async () => {
    const { calls } = mockApi({ "GET /api/actions": [action()], "POST /api/actions/:id/respond": action({ status: "approved" }) });
    renderAt(<MyActionsPage />);
    await screen.findByText("Review and approve requirements v1");
    await userEvent.click(screen.getByRole("button", { name: /Approve/ }));
    await waitFor(() => expect(calls.find((c) => c.url === "/api/actions/ua1/respond")?.body).toMatchObject({ decision: "approved" }));
  });

  it("requires an answer before submitting a clarification", async () => {
    const { calls } = mockApi({
      "GET /api/actions": [action({ action_type: "clarification", title: "Which payment provider?" })],
      "POST /api/actions/:id/respond": action({ status: "responded" }),
    });
    renderAt(<MyActionsPage />);
    await screen.findByText("Which payment provider?");
    const submit = screen.getByRole("button", { name: "Submit response" });
    expect(submit).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Response"), "Stripe");
    await userEvent.click(submit);
    await waitFor(() => expect(calls.find((c) => c.url === "/api/actions/ua1/respond")?.body).toMatchObject({ response: "Stripe", decision: "done" }));
  });
});

describe("Requirements", () => {
  it("uploads a document and approves a pending version", async () => {
    const { calls } = mockApi({
      "GET /api/projects/:id/documents": [],
      "GET /api/projects/:id/requirements/versions": [{
        id: "v1", version_number: 1, status: "pending_approval", analysis: { open_questions: [{ question: "Which roles exist?", priority: "high" }] },
        change_summary: null, source_document_ids: [], created_by: "agent", approved_at: null, approved_by: null, review_comment: null, created_at: "2026-12-01T00:00:00Z",
      }],
      "GET /api/projects/:id/requirements/versions/:v/items": [{ id: "r1", code: "FR-001", category: "functional", title: "Users can log in", description: "", priority: "high", source: "doc", change_type: null }],
      "POST /api/projects/:id/documents": { id: "d1" },
      "POST /api/projects/:id/requirements/versions/:v/approve": { status: "approved" },
    });
    renderAt(<RequirementsPage />, { route: "/projects/p1/requirements", path: "/projects/:projectId/requirements" });
    expect(await screen.findByText("Users can log in")).toBeInTheDocument();
    expect(screen.getByText("Which roles exist?")).toBeInTheDocument();
    await userEvent.upload(screen.getByTestId("doc-upload"), new File(["x"], "brd.txt", { type: "text/plain" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/projects/p1/documents")).toBe(true));
    // Rejecting requires a comment; approving does not.
    expect(screen.getByRole("button", { name: /Reject with comment/ })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: /^Approve$/ }));
    await waitFor(() => expect(calls.find((c) => c.url.endsWith("/versions/v1/approve"))?.body).toMatchObject({ approved: true }));
  });
});

describe("LLM providers", () => {
  it("never renders secrets and shows connection test results", async () => {
    const { calls } = mockApi({
      "GET /api/providers": { default_provider_id: "pr1", providers: [provider(), provider({ id: "pr2", name: "Claude", provider_type: "anthropic", requires_api_key: true, has_credentials: true, credential_source: "stored", credential_hint: "sk-a…9f" })] },
      "GET /api/providers/types": [],
      "POST /api/providers/:id/test": { ok: false, message: "authentication failed (401)", latency_ms: null, models: [] },
    });
    renderAt(<ProvidersPage />);
    const card = await screen.findByTestId("provider-anthropic");
    expect(within(card).getByText(/Stored encrypted \(sk-a…9f\)/)).toBeInTheDocument();
    await userEvent.click(within(card).getByRole("button", { name: /Test/ }));
    expect(await within(card).findByText(/authentication failed/)).toBeInTheDocument();
    expect(calls.some((c) => c.url === "/api/providers/pr2/test")).toBe(true);
  });
});
