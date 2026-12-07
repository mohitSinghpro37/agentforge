import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router-dom";
import { Layout } from "@/components/layout/Layout";
import { EmptyState, Spinner } from "@/components/ui/feedback";

const Dashboard = lazy(() => import("@/pages/Dashboard"));
const Projects = lazy(() => import("@/pages/Projects"));
const CreateProject = lazy(() => import("@/pages/CreateProject"));
const ProjectOverview = lazy(() => import("@/pages/ProjectOverview"));
const Requirements = lazy(() => import("@/pages/Requirements"));
const Architecture = lazy(() => import("@/pages/Architecture"));
const Tasks = lazy(() => import("@/pages/Tasks"));
const Communication = lazy(() => import("@/pages/Communication"));
const Reviews = lazy(() => import("@/pages/Reviews"));
const Security = lazy(() => import("@/pages/Security"));
const Files = lazy(() => import("@/pages/Files"));
const BuildTest = lazy(() => import("@/pages/BuildTest"));
const Deployment = lazy(() => import("@/pages/Deployment"));
const ProjectAgents = lazy(() => import("@/pages/ProjectAgents"));
const Agents = lazy(() => import("@/pages/Agents"));
const AgentConfig = lazy(() => import("@/pages/AgentConfig"));
const MyActions = lazy(() => import("@/pages/MyActions"));
const Providers = lazy(() => import("@/pages/Providers"));
const Logs = lazy(() => import("@/pages/Logs"));
const Settings = lazy(() => import("@/pages/Settings"));

export default function App() {
  return (
    <Suspense fallback={<Spinner className="p-8" />}>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Dashboard />} />
          <Route path="projects" element={<Projects />} />
          <Route path="projects/new" element={<CreateProject />} />
          <Route path="projects/:projectId">
            <Route index element={<ProjectOverview />} />
            <Route path="requirements" element={<Requirements />} />
            <Route path="architecture" element={<Architecture />} />
            <Route path="tasks" element={<Tasks />} />
            <Route path="communication" element={<Communication />} />
            <Route path="reviews" element={<Reviews />} />
            <Route path="security" element={<Security />} />
            <Route path="files" element={<Files />} />
            <Route path="builds" element={<BuildTest />} />
            <Route path="deployment" element={<Deployment />} />
            <Route path="logs" element={<Logs />} />
            <Route path="agents" element={<ProjectAgents />} />
          </Route>
          <Route path="agents" element={<Agents />} />
          <Route path="agents/:agentId" element={<AgentConfig />} />
          <Route path="actions" element={<MyActions />} />
          <Route path="providers" element={<Providers />} />
          <Route path="logs" element={<Logs />} />
          <Route path="settings" element={<Settings />} />
          <Route path="*" element={<EmptyState title="Page not found" />} />
        </Route>
      </Routes>
    </Suspense>
  );
}
