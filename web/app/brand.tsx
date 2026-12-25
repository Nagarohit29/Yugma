import Link from "next/link";
export function Brand() {
  return (
    <Link className="brand" href="/" aria-label="Yugma home">
      <svg
        width="30"
        height="30"
        viewBox="0 0 30 30"
        fill="none"
        aria-hidden="true"
        strokeLinecap="round"
        strokeWidth="3.2"
      >
        <path d="M4 6C4 14 10 16 15 16" stroke="var(--blue)" />
        <path d="M26 6C26 14 20 16 15 16" stroke="var(--orange)" />
        <path d="M15 16V25" stroke="currentColor" />
        <circle cx="15" cy="16" r="2.6" fill="currentColor" />
      </svg>
      Yugma
    </Link>
  );
}
