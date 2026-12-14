export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function send(path: string, init: RequestInit): Promise<Response> {
  let r = await fetch(path, init);
  if (r.status === 401 && !path.startsWith("/api/auth/")) {
    const refreshed = await fetch("/api/auth/refresh", { method: "POST" });
    if (refreshed.ok) r = await fetch(path, init);
  }
  return r;
}

async function fail(r: Response): Promise<never> {
  let message = "Something went wrong. Try again.";
  try {
    const body = await r.json();
    if (typeof body.detail === "string") message = body.detail;
    else if (Array.isArray(body.detail)) message = "Check the email and use a password of at least 10 characters.";
  } catch {}
  throw new ApiError(r.status, message);
}

export async function download(path: string, filename: string) {
  const r = await send(path, {});
  if (!r.ok) return fail(r);
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const r = await send(path, init);
  if (!r.ok) return fail(r);
  return r.status === 204 ? (undefined as T) : r.json();
}

export const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

export type Doc = { id: string; filename: string; size: number; status: "processing" | "ready" | "failed"; error: string | null; tags: string[] };
export type Source = { n: number; document_id: string; filename: string; page: number | null; score: number; snippet: string };
export type Msg = { role: "user" | "assistant"; content: string; sources?: Source[] | null };
export type Convo = { id: string; title: string };
export type Health = { api: boolean; ollama: { ok: boolean; missing: string[] } };

export async function* streamChat(body: object, signal: AbortSignal): AsyncGenerator<{ event: string; data: any }> {
  const r = await send("/api/chat", { ...json("POST", body), signal });
  if (!r.ok || !r.body) return fail(r);
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let cut: number;
    while ((cut = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, cut);
      buf = buf.slice(cut + 2);
      const event = /^event: (.*)$/m.exec(block)?.[1];
      const data = /^data: (.*)$/m.exec(block)?.[1];
      if (event && data) yield { event, data: JSON.parse(data) };
    }
  }
}
