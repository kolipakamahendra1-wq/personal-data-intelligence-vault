"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import ThemeToggle from "@/components/ThemeToggle";
import { api, type Health } from "@/lib/api";

export default function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [email, setEmail] = useState<string | null>(null);
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => {
    api<{ email: string }>("/api/auth/me").then((u) => setEmail(u.email)).catch(() => router.replace("/login"));
    const check = () => api<Health>("/api/health").then(setHealth).catch(() => setHealth(null));
    check();
    const t = setInterval(check, 15000);
    return () => clearInterval(t);
  }, [router]);

  async function signOut() {
    await api("/api/auth/logout", { method: "POST" });
    router.replace("/");
  }

  if (!email) return null;
  const problem = health && !health.ollama.ok
    ? health.ollama.missing.length === 2 || health.ollama.missing.length === 0
      ? "Ollama is not reachable. Start Ollama, then try again."
      : `Ollama is running but is missing: ${health.ollama.missing.join(", ")}. Pull the model with ollama pull.`
    : null;

  return (
    <>
      <header className="shell-head">
        <div className="wrap">
          <div className="row">
            <Link href="/" className="brand">Vault</Link>
            <nav className="nav" aria-label="Main">
              <Link href="/app/documents" aria-current={path.endsWith("/documents") ? "page" : undefined}>Documents</Link>
              <Link href="/app/chat" aria-current={path.endsWith("/chat") ? "page" : undefined}>Chat</Link>
              <Link href="/app/activity" aria-current={path.endsWith("/activity") ? "page" : undefined}>Activity</Link>
            </nav>
          </div>
          <div className="row">
            <span className="small muted">{email}</span>
            <ThemeToggle />
            <button className="btn ghost small" onClick={signOut}>Sign out</button>
          </div>
        </div>
      </header>
      {problem && <div className="banner" role="alert"><div className="wrap">{problem}</div></div>}
      <main className="wrap page">{children}</main>
    </>
  );
}
