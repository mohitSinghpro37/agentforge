import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { LiveEvent } from "@/lib/types";

export type ConnectionState = "connecting" | "open" | "closed";

interface AppState {
  theme: "light" | "dark";
  sidebarCollapsed: boolean;
  connection: ConnectionState;
  events: LiveEvent[];
  setTheme: (t: "light" | "dark") => void;
  toggleSidebar: () => void;
  setConnection: (c: ConnectionState) => void;
  addEvent: (e: LiveEvent) => void;
  clearEvents: () => void;
}

const MAX_EVENTS = 200;

export const useAppStore = create<AppState>()(
  persist(
    (set) => ({
      theme: "light",
      sidebarCollapsed: false,
      connection: "connecting",
      events: [],
      setTheme: (theme) => set({ theme }),
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
      setConnection: (connection) => set({ connection }),
      addEvent: (e) => set((s) => ({ events: [e, ...s.events].slice(0, MAX_EVENTS) })),
      clearEvents: () => set({ events: [] }),
    }),
    { name: "agentforge-ui", partialize: (s) => ({ theme: s.theme, sidebarCollapsed: s.sidebarCollapsed }) },
  ),
);
