import { useEffect } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useAppStore } from "@/store/app";
import type { LiveEvent } from "@/lib/types";

/** Which cached queries each server event makes stale. Keys are prefixes of query keys. */
const INVALIDATES: Record<string, string[][]> = {
  "project.updated": [["projects"], ["project"], ["dashboard"]],
  "project.progress": [["projects"], ["project"], ["dashboard"]],
  "task.created": [["tasks"], ["project"], ["dashboard"]],
  "task.updated": [["tasks"], ["task"], ["project"], ["dashboard"], ["agents"]],
  "execution.created": [["executions"], ["agents"], ["dashboard"]],
  "execution.updated": [["executions"], ["agents"], ["dashboard"], ["task"]],
  "execution.log": [["logs"]],
  "message.created": [["messages"]],
  "action.created": [["actions"], ["dashboard"], ["project"]],
  "action.updated": [["actions"], ["dashboard"], ["project"]],
  "requirements.analyzed": [["requirements"], ["versions"]],
  "file.written": [["files"]],
  "review.started": [["reviews"]],
  "review.stage": [["reviews"]],
  "review.completed": [["reviews"], ["findings"], ["security"], ["test-runs"], ["tasks"]],
  "command.finished": [["test-runs"]],
  "deployment.updated": [["deployments"], ["project"]],
};

export function applyEvent(qc: QueryClient, event: LiveEvent): void {
  for (const key of INVALIDATES[event.type] ?? []) void qc.invalidateQueries({ queryKey: key });
}

export function wsUrl(): string {
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${window.location.host}/ws`;
}

/** Opens one WebSocket for the app, reconnects with backoff, and keeps queries fresh. */
export function useLiveEvents(): void {
  const qc = useQueryClient();
  const setConnection = useAppStore((s) => s.setConnection);
  const addEvent = useAppStore((s) => s.addEvent);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let retry = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let disposed = false;

    const connect = () => {
      if (disposed || typeof WebSocket === "undefined") return;
      setConnection("connecting");
      socket = new WebSocket(wsUrl());
      socket.onopen = () => {
        retry = 0;
        setConnection("open");
      };
      socket.onmessage = (msg) => {
        let event: LiveEvent;
        try {
          event = JSON.parse(String(msg.data)) as LiveEvent;
        } catch {
          return;
        }
        if (event.type === "ping" || event.type === "connected") return;
        addEvent(event);
        applyEvent(qc, event);
      };
      socket.onclose = () => {
        setConnection("closed");
        if (disposed) return;
        retry = Math.min(retry + 1, 6);
        timer = setTimeout(connect, 500 * 2 ** retry);
      };
      socket.onerror = () => socket?.close();
    };
    connect();
    return () => {
      disposed = true;
      if (timer) clearTimeout(timer);
      socket?.close();
    };
  }, [qc, setConnection, addEvent]);
}
