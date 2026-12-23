/** The HiRa name, drawn from our own shapes. The "i" is a person, because people make the decisions. */
export function Logo({ height = 34, ink = "var(--ink)", person = "var(--agent)" }: { height?: number; ink?: string; person?: string }) {
  return (
    <svg viewBox="0 12 246 92" height={height} role="img" aria-label="HiRa" style={{ display: "block" }}>
      <path d="M12 22V96 M60 22V96 M12 58H60 M124 96V28.5H147a18 18 0 0 1 0 36H124 M147 64L169 96 M233 71a20.5 20.5 0 1 1-41 0a20.5 20.5 0 1 1 41 0 M233 44V96"
        fill="none" stroke={ink} strokeWidth="13" />
      <circle cx="92" cy="28" r="9" fill={person} />
      <path d="M78 96V58a14 14 0 0 1 28 0V96Z" fill={person} />
    </svg>
  );
}
