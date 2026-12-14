"use client";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, json, type Doc } from "@/lib/api";

const ACCEPT = ".pdf,.docx,.txt,.md";
const size = (b: number) => (b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);

export default function Documents() {
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [error, setError] = useState("");
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const [tag, setTag] = useState("");

  const load = useCallback(() => api<Doc[]>("/api/documents").then(setDocs).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!docs?.some((d) => d.status === "processing")) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [docs, load]);

  async function upload(files: FileList | File[]) {
    setError("");
    for (const file of Array.from(files)) {
      const body = new FormData();
      body.append("file", file);
      try {
        await api("/api/documents", { method: "POST", body });
      } catch (e) {
        setError(`${file.name}: ${e instanceof Error ? e.message : "upload failed"}`);
      }
    }
    load();
  }

  const tags = [...new Set(docs?.flatMap((d) => d.tags) ?? [])].sort();
  const shown = docs?.filter((d) => !tag || d.tags.includes(tag));
  const saveTags = (d: Doc, value: string) => {
    const next = value.split(",").map((t) => t.trim()).filter(Boolean);
    if (next.join(",") === d.tags.join(",")) return;
    api(`/api/documents/${d.id}`, json("PATCH", { tags: next })).then(load).catch((e) => setError(e.message));
  };
  const remove = (d: Doc) => api(`/api/documents/${d.id}`, { method: "DELETE" }).then(load).catch((e) => setError(e.message));
  const reprocess = (d: Doc) => api(`/api/documents/${d.id}/reprocess`, { method: "POST" }).then(load).catch((e) => setError(e.message));

  return (
    <>
      <h2>Documents</h2>
      <div
        className={`drop${over ? " over" : ""}`}
        style={{ marginTop: "var(--s2)" }}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}
      >
        <p>{docs?.length === 0 ? "Upload your first document" : "Drop files here"}</p>
        <p className="small muted">PDF, DOCX, TXT or Markdown, up to 20 MB each.</p>
        <input ref={input} type="file" accept={ACCEPT} multiple hidden onChange={(e) => e.target.files && upload(e.target.files)} />
        <button className="btn" onClick={() => input.current?.click()}>Choose files</button>
      </div>
      {error && <p className="error" role="alert" style={{ marginTop: "var(--s2)" }}>{error}</p>}

      {tags.length > 0 && (
        <div className="row" style={{ marginTop: "var(--s3)" }} role="group" aria-label="Filter by tag">
          {["", ...tags].map((t) => (
            <button key={t || "all"} className={`btn small${t === tag ? "" : " ghost"}`} aria-pressed={t === tag} onClick={() => setTag(t)}>
              {t || "All"}
            </button>
          ))}
        </div>
      )}

      {shown && shown.length > 0 && (
        <ul className="docs">
          {shown.map((d) => (
            <li className="doc" key={d.id}>
              <div>
                <div className="name">{d.filename}</div>
                <div className="small muted">{size(d.size)}</div>
                {d.error && <div className="small error">{d.error}</div>}
                <input
                  className="tags"
                  key={d.tags.join()}
                  defaultValue={d.tags.join(", ")}
                  placeholder="Tags, comma separated"
                  aria-label={`Tags for ${d.filename}`}
                  onBlur={(e) => saveTags(d, e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
                />
              </div>
              <div className="row">
                <span className={`status ${d.status}`}>{d.status === "processing" ? "Processing" : d.status === "ready" ? "Ready" : "Failed"}</span>
                {d.status !== "processing" && <button className="btn ghost small" onClick={() => reprocess(d)}>Re-process</button>}
                <button className="btn danger small" onClick={() => remove(d)} aria-label={`Delete ${d.filename}`}>Delete</button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {docs?.some((d) => d.status === "ready") && (
        <p style={{ marginTop: "var(--s3)" }}><Link className="btn" href="/app/chat">Chat with your documents</Link></p>
      )}
    </>
  );
}
