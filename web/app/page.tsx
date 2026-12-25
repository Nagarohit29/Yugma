import Link from "next/link";
import { Brand } from "./brand";

const repo = "https://github.com/Nagarohit29/Yugma";
export default function Home() {
  return (
    <div className="marketing">
      <nav>
        <Brand />
        <div>
          <a className="desktop" href="#how">
            How it works
          </a>
          <Link className="desktop" href="/research">
            Research
          </Link>
          <Link href="/login">Log in</Link>
          <Link className="btn" href="/signup">
            Sign up
          </Link>
        </div>
      </nav>
      <main>
        <section className="hero">
          <span>Agentic AI · Dual-Path Verification</span>
          <h1>Trustworthy answers, verified twice.</h1>
          <p>
            Yugma answers business questions in plain language by solving them
            two different ways. See where SQL and Python agree and inspect both
            results when they disagree.
          </p>
          <div className="actions">
            <Link className="btn orange" href="/signup">
              Get started free
            </Link>
            <a className="btn outline" href="#how">
              See how it works
            </a>
          </div>
        </section>
        <section className="features" id="how">
          <h2>Built on one idea: don’t just answer — agree.</h2>
          <div>
            {[
              [
                "Two independent paths",
                "A SQL query and a Python calculation each answer your question using the same dataset.",
              ],
              [
                "Cross-checked, not guessed",
                "Yugma compares both answers. If they disagree after a retry, you can inspect the differences.",
              ],
              [
                "Built for real, messy data",
                "Explore how missing values, duplicate rows and inconsistent dates affect e-commerce analytics.",
              ],
            ].map(([title, copy], i) => (
              <article key={title}>
                <svg
                  width="26"
                  height="26"
                  viewBox="0 0 24 24"
                  aria-hidden="true"
                  fill="none"
                  stroke="var(--blue)"
                  strokeWidth="1.8"
                  strokeLinecap="round"
                >
                  {
                    [
                      <g key="paths">
                        <rect x="3" y="4" width="8" height="8" rx="2" />
                        <rect
                          x="13"
                          y="12"
                          width="8"
                          height="8"
                          rx="2"
                          stroke="var(--orange)"
                        />
                        <path
                          d="M7 12v2a2 2 0 0 0 2 2h4"
                          stroke="currentColor"
                        />
                      </g>,
                      <path key="tick" d="M4 12l5 5L20 6" strokeWidth="2.2" />,
                      <g key="curve">
                        <path
                          d="M3 18c3-9 6-12 9-12s6 3 9 12"
                          stroke="var(--orange)"
                        />
                        <path d="M3 18h18" stroke="currentColor" />
                      </g>,
                    ][i]
                  }
                </svg>
                <h3>{title}</h3>
                <p>{copy}</p>
              </article>
            ))}
          </div>
        </section>
        <section className="cta">
          <h2>See your data answer back — twice-checked.</h2>
          <Link className="btn outline" href="/signup">
            Create your free account
          </Link>
        </section>
      </main>
      <footer>
        <span>© 2026 Yugma</span>
        <div>
          <Link href="/research">Research</Link>
          <a href={repo}>GitHub</a>
          <Link href="/login">Log in</Link>
        </div>
      </footer>
    </div>
  );
}
