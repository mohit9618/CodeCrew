// The CodeCrew wordmark, drawn as SVG so it stays sharp at any size.
const BROWN = "#4e3123";
const BLUE = "#5aa7e0";

export default function Logo() {
  return (
    <svg
      viewBox="0 0 488 112"
      role="img"
      aria-label="CodeCrew"
      style={{ width: "min(450px, 100%)", height: "auto" }}
      fill="none"
      strokeWidth="15"
      strokeLinejoin="round"
    >
      <defs>
        <linearGradient id="crew" gradientUnits="userSpaceOnUse" x1="220" y1="0" x2="480" y2="0">
          <stop offset="0" stopColor={BLUE} />
          <stop offset="0.5" stopColor="#a8795c" />
          <stop offset="1" stopColor="#6b4532" />
        </linearGradient>
      </defs>

      {/* C with a code bracket */}
      <path d="M75 33 A35 35 0 1 0 75 79" stroke={BLUE} strokeWidth="17" />
      <path d="M53 44 L41 56 L53 68" stroke={BLUE} strokeWidth="7" strokeLinecap="round" />

      {/* o, d, e */}
      <g stroke={BROWN}>
        <circle cx="112" cy="74" r="20" />
        <path d="M105 74 H119" stroke={BLUE} strokeWidth="6" strokeLinecap="round" />
        <circle cx="165" cy="74" r="20" />
        <path d="M185 14 V101" />
        <path d="M203 74 H243 A20 20 0 1 0 237 88" />
      </g>

      {/* Crew; the three dots make the w a team */}
      <g stroke="url(#crew)">
        <path d="M322 33 A35 35 0 1 0 322 79" strokeWidth="17" />
        <path d="M341 101 V73 Q341 54 366 54" />
        <path d="M371 74 H411 A20 20 0 1 0 405 88" />
        <path d="M424 55 L437 94 L450 62 L463 94 L476 55" strokeWidth="13" />
      </g>
      <g fill="url(#crew)">
        <circle cx="424" cy="38" r="8" />
        <circle cx="450" cy="38" r="8" />
        <circle cx="476" cy="38" r="8" />
      </g>
    </svg>
  );
}