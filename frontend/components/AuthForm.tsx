"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, json } from "@/lib/api";

export default function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const register = mode === "register";

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError("");
    try {
      await api(`/api/auth/${mode}`, json("POST", { email: f.get("email"), password: f.get("password") }));
      router.push("/app/documents");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
      setBusy(false);
    }
  }

  return (
    <main className="auth">
      <form className="card" onSubmit={submit}>
        <Link href="/" className="brand">Vault</Link>
        <h2>{register ? "Create your vault" : "Sign in"}</h2>
        <label>
          Email
          <input name="email" type="email" autoComplete="email" required />
        </label>
        <label>
          Password
          <input name="password" type="password" autoComplete={register ? "new-password" : "current-password"} minLength={register ? 10 : 1} required />
          {register && <span className="field-hint">At least 10 characters.</span>}
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="btn" disabled={busy}>{register ? "Create account" : "Sign in"}</button>
        <p className="small muted">
          {register ? <>Already have a vault? <Link href="/login">Sign in</Link></> : <>New here? <Link href="/register">Create a vault</Link></>}
        </p>
      </form>
    </main>
  );
}
