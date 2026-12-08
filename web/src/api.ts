export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { error?: { message?: string } } | null;
    throw new Error(body?.error?.message ?? `Request failed (${response.status})`);
  }
  return (await response.json()) as T;
}

export function connectLive(onMessage: (message: Record<string, unknown>) => void): () => void {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${proto}://${location.host}/ws/live`);
  socket.addEventListener("open", () => {
    socket.send(JSON.stringify({ type: "hello", protocol: 1 }));
  });
  socket.addEventListener("message", (event) => {
    const data = JSON.parse(String(event.data)) as Record<string, unknown>;
    onMessage(data);
    if (data.type === "pids" && Array.isArray(data.supported)) {
      const keys = data.supported
        .map((pid) => (pid && typeof pid === "object" && "key" in pid ? String(pid.key) : ""))
        .filter(Boolean);
      socket.send(JSON.stringify({ type: "subscribe", keys }));
    }
  });
  return () => socket.close();
}
