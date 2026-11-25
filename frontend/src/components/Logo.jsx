/** Wordmark: a page with a highlighted line - "the part of the document that answers you". */
export default function Logo({ size = 22, withName = true }) {
  return (
    <span className="logo">
      <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
        <rect x="4" y="2.5" width="16" height="19" rx="2" fill="none" stroke="currentColor" strokeWidth="1.6" />
        <line x1="7.5" y1="7.5" x2="16.5" y2="7.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
        <rect x="6.5" y="10.6" width="11" height="3.2" rx="0.8" fill="var(--accent)" />
        <line x1="7.5" y1="17" x2="13.5" y2="17" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
      </svg>
      {withName && <span className="logo-name">Intellidoc</span>}
    </span>
  );
}
