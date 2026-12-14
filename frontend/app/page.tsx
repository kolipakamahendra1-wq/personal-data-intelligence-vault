import Link from "next/link";
import ThemeToggle from "@/components/ThemeToggle";

export default function Landing() {
  return (
    <>
      <header className="wrap topbar">
        <span className="brand">Vault</span>
        <div className="row">
          <ThemeToggle />
          <Link className="btn ghost small" href="/login">Sign in</Link>
        </div>
      </header>

      <main className="wrap">
        <section className="hero">
          <div>
            <h1>Ask your documents. Nothing leaves home.</h1>
            <p className="lede">Upload PDFs, notes and contracts, then chat with them. A model on your own computer reads them and cites its sources.</p>
            <div className="row">
              <Link className="btn" href="/register">Create your vault</Link>
              <Link className="btn ghost" href="/login">Sign in</Link>
            </div>
          </div>

          <figure className="ledger" aria-label="Sample answer with citations" style={{ margin: 0 }}>
            <p className="q">When does the lease renew?</p>
            <p className="a">
              The lease renews automatically on 1 March unless you give 60 days written notice <span className="cite">[1]</span>. Rent
              rises by the index named in the schedule <span className="cite">[2]</span>.
            </p>
            <div className="src">
              <span><b>[1]</b> lease-agreement.pdf, page 4</span>
              <span><b>[2]</b> lease-agreement.pdf, page 9</span>
            </div>
            <p className="note">Sample text. Your answers cite your own files.</p>
          </figure>
        </section>

        <section className="facts" aria-label="How privacy works">
          <div>
            <h3>Runs on your hardware</h3>
            <p>Embedding and answering both use Ollama on your machine. No document text is sent to an outside AI service.</p>
          </div>
          <div>
            <h3>Encrypted on disk</h3>
            <p>Files are encrypted before they are saved. Passwords are hashed with Argon2.</p>
          </div>
          <div>
            <h3>Yours alone</h3>
            <p>Every search is filtered to your account, so other users never see your documents or chats.</p>
          </div>
        </section>
      </main>

      <footer className="wrap footer">Self-hosted. No telemetry, no analytics.</footer>
    </>
  );
}
