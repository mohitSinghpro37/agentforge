import { NavLink, Outlet, useLocation, useMatch } from "react-router-dom";
import {
  Activity, Bot, Boxes, ClipboardCheck, Code2, FileText, FolderGit2, Gauge, GitBranch, Hammer, Inbox, KanbanSquare,
  LayoutDashboard, Moon, PanelLeftClose, PanelLeftOpen, Plug, Rocket, ScrollText, Settings, ShieldAlert, Sun, Users, MessagesSquare, Layers,
} from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { useAppStore } from "@/store/app";
import { useActions, useProject } from "@/hooks/api";
import { useLiveEvents } from "@/hooks/useLiveEvents";
import { Toaster } from "@/components/ui/toast";

function NavItem({ to, icon, label, badge, collapsed, end }: { to: string; icon: ReactNode; label: string; badge?: number; collapsed: boolean; end?: boolean }) {
  return (
    <NavLink
      to={to}
      end={end}
      title={label}
      className={({ isActive }) =>
        cn(
          "flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-sm transition-colors",
          isActive ? "bg-primary/10 font-medium text-primary" : "text-muted-foreground hover:bg-accent hover:text-foreground",
        )
      }
    >
      <span className="shrink-0 [&>svg]:h-4 [&>svg]:w-4">{icon}</span>
      {!collapsed && <span className="flex-1 truncate">{label}</span>}
      {!collapsed && badge ? <span className="rounded-full bg-amber-500 px-1.5 text-xs font-semibold text-white">{badge}</span> : null}
    </NavLink>
  );
}

function ProjectNav({ projectId, collapsed }: { projectId: string; collapsed: boolean }) {
  const { data: project } = useProject(projectId);
  const base = `/projects/${projectId}`;
  const items: [string, ReactNode, string][] = [
    ["", <Gauge />, "Overview"],
    ["requirements", <FileText />, "Requirements"],
    ["architecture", <Layers />, "Architecture"],
    ["tasks", <KanbanSquare />, "Tasks"],
    ["communication", <MessagesSquare />, "Agent communication"],
    ["reviews", <ClipboardCheck />, "Code review"],
    ["security", <ShieldAlert />, "Security review"],
    ["files", <Code2 />, "Generated files"],
    ["builds", <Hammer />, "Build & test"],
    ["deployment", <Rocket />, "Deployment"],
    ["logs", <ScrollText />, "Execution logs"],
    ["agents", <Users />, "Project agents"],
  ];
  return (
    <div className="mt-4">
      {!collapsed && (
        <div className="mb-1 truncate px-2.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground" title={project?.name}>
          {project?.name ?? "Project"}
        </div>
      )}
      <div className="space-y-0.5">
        {items.map(([path, icon, label]) => (
          <NavItem key={path} to={path ? `${base}/${path}` : base} end={!path} icon={icon} label={label} collapsed={collapsed} />
        ))}
      </div>
    </div>
  );
}

function ConnectionDot() {
  const connection = useAppStore((s) => s.connection);
  const label = { open: "Live", connecting: "Connecting…", closed: "Offline — reconnecting" }[connection];
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground" title="Real-time updates (WebSocket)">
      <span className={cn("h-2 w-2 rounded-full", connection === "open" ? "bg-emerald-500" : connection === "connecting" ? "bg-amber-500" : "bg-red-500")} />
      {label}
    </span>
  );
}

export function Layout() {
  useLiveEvents();
  const { theme, setTheme, sidebarCollapsed: collapsed, toggleSidebar } = useAppStore();
  const match = useMatch("/projects/:projectId/*");
  const projectId = match?.params.projectId && match.params.projectId !== "new" ? match.params.projectId : undefined;
  const { data: pending } = useActions({ status: "pending" });
  const location = useLocation();

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
  }, [theme]);

  return (
    <div className="flex min-h-screen">
      <aside className={cn("sticky top-0 flex h-screen shrink-0 flex-col border-r bg-card transition-all", collapsed ? "w-14" : "w-60")}>
        <div className="flex h-14 items-center gap-2 border-b px-3">
          <Boxes className="h-5 w-5 shrink-0 text-primary" />
          {!collapsed && <span className="font-semibold">AgentForge</span>}
        </div>
        <nav className="flex-1 overflow-y-auto p-2">
          <div className="space-y-0.5">
            <NavItem to="/" end icon={<LayoutDashboard />} label="Dashboard" collapsed={collapsed} />
            <NavItem to="/projects" end icon={<FolderGit2 />} label="Projects" collapsed={collapsed} />
            <NavItem to="/actions" icon={<Inbox />} label="My actions" badge={pending?.length} collapsed={collapsed} />
            <NavItem to="/agents" icon={<Bot />} label="Agents" collapsed={collapsed} />
            <NavItem to="/providers" icon={<Plug />} label="LLM providers" collapsed={collapsed} />
            <NavItem to="/logs" icon={<Activity />} label="Execution logs" collapsed={collapsed} />
            <NavItem to="/settings" icon={<Settings />} label="Settings" collapsed={collapsed} />
          </div>
          {projectId && <ProjectNav projectId={projectId} collapsed={collapsed} />}
        </nav>
        <div className="border-t p-2">
          <button type="button" onClick={toggleSidebar} className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-sm text-muted-foreground hover:bg-accent" aria-label="Toggle sidebar">
            {collapsed ? <PanelLeftOpen className="h-4 w-4" /> : <PanelLeftClose className="h-4 w-4" />}
            {!collapsed && "Collapse"}
          </button>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b bg-background/95 px-6 backdrop-blur">
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <GitBranch className="h-4 w-4" />
            <span className="truncate">{location.pathname}</span>
          </div>
          <div className="flex items-center gap-4">
            <ConnectionDot />
            <button
              type="button"
              aria-label="Toggle theme"
              className="rounded-md p-1.5 text-muted-foreground hover:bg-accent"
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            >
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </header>
        <main className="mx-auto w-full max-w-[1500px] flex-1 p-6">
          <Outlet />
        </main>
      </div>
      <Toaster />
    </div>
  );
}
