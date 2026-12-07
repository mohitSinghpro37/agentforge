import { describe, expect, it, vi } from "vitest";
import { act, render } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { applyEvent, useLiveEvents } from "@/hooks/useLiveEvents";
import { useAppStore } from "@/store/app";

class FakeSocket {
  static instances: FakeSocket[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((m: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  url: string;
  constructor(url: string) {
    this.url = url;
    FakeSocket.instances.push(this);
  }
  close() {
    this.onclose?.();
  }
}

function Probe() {
  useLiveEvents();
  return null;
}

describe("live updates", () => {
  it("invalidates the queries affected by an event", () => {
    const qc = new QueryClient();
    const spy = vi.spyOn(qc, "invalidateQueries");
    applyEvent(qc, { type: "task.updated", project_id: "p1", data: {}, ts: "" });
    const keys = spy.mock.calls.map((c) => (c[0] as { queryKey: unknown[] }).queryKey[0]);
    expect(keys).toEqual(expect.arrayContaining(["tasks", "project", "dashboard"]));
  });

  it("connects, records events and refreshes data", () => {
    vi.stubGlobal("WebSocket", FakeSocket as unknown as typeof WebSocket);
    const qc = new QueryClient();
    const spy = vi.spyOn(qc, "invalidateQueries");
    const { unmount } = render(<QueryClientProvider client={qc}><Probe /></QueryClientProvider>);
    const sock = FakeSocket.instances.at(-1)!;
    expect(sock.url).toMatch(/\/ws$/);
    act(() => sock.onopen?.());
    expect(useAppStore.getState().connection).toBe("open");
    act(() => sock.onmessage?.({ data: JSON.stringify({ type: "action.created", project_id: "p1", data: { title: "Approve deployment" }, ts: "2026-12-01T00:00:00Z" }) }));
    expect(useAppStore.getState().events[0].data.title).toBe("Approve deployment");
    expect(spy).toHaveBeenCalledWith({ queryKey: ["actions"] });
    act(() => sock.onmessage?.({ data: JSON.stringify({ type: "ping" }) }));
    expect(useAppStore.getState().events).toHaveLength(1);
    unmount();
    vi.unstubAllGlobals();
  });
});
