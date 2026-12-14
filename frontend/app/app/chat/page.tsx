"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, download, streamChat, type Convo, type Doc, type Msg, type Source } from "@/lib/api";

export default function Chat() {
  const [docs, setDocs] = useState<Doc[]>([]);
  const [convos, setConvos] = useState<Convo[]>([]);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [cid, setCid] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const abort = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);

  const loadConvos = useCallback(() => api<Convo[]>("/api/conversations").then(setConvos).catch(() => {}), []);
  useEffect(() => {
    api<Doc[]>("/api/documents").then((d) => setDocs(d.filter((x) => x.status === "ready"))).catch(() => {});
    loadConvos();
    return () => abort.current?.abort();
  }, [loadConvos]);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [msgs]);

  async function open(id: string | null) {
    abort.current?.abort();
    setBusy(false);
    setError("");
    setCid(id);
    setMsgs(id ? await api<Msg[]>(`/api/conversations/${id}/messages`).catch(() => []) : []);
  }

  async function remove(id: string) {
    await api(`/api/conversations/${id}`, { method: "DELETE" });
    if (id === cid) open(null);
    loadConvos();
  }

  async function send(e: React.FormEvent) {
    e.preventDefault();
    const question = text.trim();
    if (!question || busy) return;
    setText("");
    setError("");
    setBusy(true);
    setMsgs((m) => [...m, { role: "user", content: question }, { role: "assistant", content: "" }]);
    const ctl = (abort.current = new AbortController());
    const patch = (fn: (m: Msg) => Msg) => setMsgs((all) => all.map((m, i) => (i === all.length - 1 ? fn(m) : m)));
    try {
      for await (const { event, data } of streamChat({ message: question, conversation_id: cid, document_ids: picked.size ? [...picked] : null }, ctl.signal)) {
        if (event === "meta") setCid(data.conversation_id);
        else if (event === "sources") patch((m) => ({ ...m, sources: data as Source[] }));
        else if (event === "token") patch((m) => ({ ...m, content: m.content + data }));
        else if (event === "error") setError(String(data));
      }
      loadConvos();
    } catch (err) {
      if (!ctl.signal.aborted) {
        setError(err instanceof Error ? err.message : "The answer could not be generated.");
        setMsgs((all) => (all[all.length - 1]?.content === "" ? all.slice(0, -1) : all));
      }
    } finally {
      setBusy(false);
    }
  }

  const toggle = (id: string) => setPicked((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });

  return (
    <div className="chat">
      <aside className="side">
        <button className="btn ghost small" onClick={() => open(null)}>New chat</button>
        <section>
          <h3>Search in</h3>
          {docs.some((d) => d.tags.length > 0) && (
            <div className="row" role="group" aria-label="Select documents by tag">
              {[...new Set(docs.flatMap((d) => d.tags))].sort().map((t) => (
                <button key={t} className="btn ghost small" onClick={() => setPicked(new Set(docs.filter((d) => d.tags.includes(t)).map((d) => d.id)))}>{t}</button>
              ))}
              {picked.size > 0 && <button className="btn ghost small" onClick={() => setPicked(new Set())}>Clear</button>}
            </div>
          )}
          {docs.length === 0 ? (
            <p className="small muted">No ready documents yet.</p>
          ) : (
            <>
              <p className="small muted">{picked.size ? `${picked.size} selected` : "All documents"}</p>
              <ul className="list">
                {docs.map((d) => (
                  <li key={d.id}>
                    <label className="check"><input type="checkbox" checked={picked.has(d.id)} onChange={() => toggle(d.id)} />{d.filename}</label>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
        {convos.length > 0 && (
          <section>
            <h3>History</h3>
            <ul className="list">
              {convos.map((c) => (
                <li key={c.id} className="row" style={{ flexWrap: "nowrap" }}>
                  <button onClick={() => open(c.id)} aria-current={c.id === cid}>{c.title}</button>
                  <button className="btn danger small" style={{ width: "auto" }} onClick={() => remove(c.id)} aria-label={`Delete chat ${c.title}`}>Delete</button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </aside>

      <section>
        {cid && msgs.length > 0 && (
          <div className="row" style={{ justifyContent: "flex-end", marginBottom: "var(--s1)" }}>
            <button className="btn ghost small" disabled={busy} onClick={() => download(`/api/conversations/${cid}/export`, "chat.md").catch((e) => setError(e.message))}>Export chat</button>
          </div>
        )}
        <div className="thread" aria-live="polite">
          {msgs.length === 0 && <p className="empty">Ask a question about your documents. Answers cite the passages they came from.</p>}
          {msgs.map((m, i) => (
            <div key={i} className={`bubble ${m.role}`}>
              {m.content || (busy && i === msgs.length - 1 ? "Thinking" : "")}
              {m.role === "assistant" && m.sources && m.sources.length > 0 && (
                <details className="sources">
                  <summary>{m.sources.length} {m.sources.length === 1 ? "source" : "sources"}</summary>
                  <ul className="list">
                    {m.sources.map((s) => (
                      <li key={s.n}>
                        <b className="cite">[{s.n}]</b> {s.filename}{s.page ? `, page ${s.page}` : ""}
                        <div className="muted">{s.snippet}</div>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
          ))}
          <div ref={end} />
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        <form className="composer" onSubmit={send}>
          <textarea
            rows={2}
            value={text}
            maxLength={4000}
            placeholder="Ask about your documents"
            aria-label="Your question"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) send(e); }}
          />
          <button className="btn" disabled={busy || !text.trim()}>Send</button>
        </form>
      </section>
    </div>
  );
}
