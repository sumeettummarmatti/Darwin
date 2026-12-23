/** The HiRa name, drawn from our own shapes. The dot of the "i" wears a cap until the new year week. */
const LETTERS = "M14 24V96 M62 24V96 M14 60H62 M97 54V96 M136 96V24H158a20 20 0 0 1 0 40H136 M160 64L182 96 M242 74a22 22 0 1 1-44 0a22 22 0 1 1 44 0 M242 52V96";
const CAP_UNTIL = new Date("2027-01-06T00:00:00+05:30");

export function Logo({ height = 34, ink = "currentColor", cap = new Date() < CAP_UNTIL }: { height?: number; ink?: string; cap?: boolean }) {
  return (
    <svg viewBox="0 -16 258 126" height={height} role="img" aria-label="HiRa" style={{ display: "block" }}>
      <path d={LETTERS} fill="none" stroke={ink} strokeWidth="15" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="97" cy={cap ? 31 : 28} r="10.5" fill="#D7263D" />
      {cap && <g transform="translate(97 26) rotate(-9)">
        <path d="M-15-5C-13-23-3-35 11-33C21-31 26-22 25-12C20-19 16-20 13-18C14-13 15-9 15-5Z" fill="#C81D35" />
        <rect x="-19" y="-9" width="38" height="10.5" rx="5.2" fill="#fff" stroke="#CFD8E3" strokeWidth="1.6" />
        <circle cx="25" cy="-8" r="6" fill="#fff" stroke="#CFD8E3" strokeWidth="1.6" />
      </g>}
    </svg>
  );
}
