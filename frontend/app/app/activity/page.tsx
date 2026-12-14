"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";

type Entry = { id: string; action: string; detail: string; created_at: string };

export default function Activity() {
  const [rows, setRows] = useState<Entry[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api<Entry[]>("/api/auth/activity").then(setRows).catch((e) => setError(e.message)); }, []);
  return (
    <>
      <h2>Activity</h2>
      <p className="muted">The last 100 actions on your account.</p>
      {error && <p className="error" role="alert">{error}</p>}
      {rows?.length === 0 && <p className="empty">Nothing recorded yet.</p>}
      <ul className="log">
        {rows?.map((r) => (
          <li key={r.id}>
            <span className="muted">{new Date(r.created_at).toLocaleString()}</span>
            <b>{r.action}</b>
            <span>{r.detail}</span>
          </li>
        ))}
      </ul>
    </>
  );
}
