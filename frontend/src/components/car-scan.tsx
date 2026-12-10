/**
 * Control-room hero scene: a wireframe car drives on a grid, its outline draws itself,
 * a scan beam sweeps it, the damaged area is framed and becomes a cited piece of evidence.
 * Pure SVG + CSS (globals.css: .car-*, .scan-beam, .damage-box, .evidence-pop).
 * The "line draw" idea comes from 21st.dev "Line Draw SVG" (pulkitxm).
 * Illustrative only: it shows the principle and displays no claim data.
 * prefers-reduced-motion freezes it on its final, fully explained frame.
 */
const CYAN = "#3ad6ee";
const BLUE = "#7b8cff";

export function CarScan({ className }: { className?: string }) {
  const body =
    "M38 150 L44 128 Q50 116 70 112 L150 104 L198 74 Q212 64 232 63 L328 63 Q350 63 364 75 L404 104 L452 110 Q478 114 482 134 L484 150 Z";
  return (
    <svg
      viewBox="0 0 520 220"
      role="img"
      aria-label="Illustration : une voiture est scannée, la zone endommagée est encadrée puis devient une preuve citée."
      className={className}
    >
      <defs>
        <linearGradient id="car-beam" x1="0" x2="1" y1="0" y2="0">
          <stop offset="0" stopColor={CYAN} stopOpacity="0" />
          <stop offset=".85" stopColor={CYAN} stopOpacity=".35" />
          <stop offset="1" stopColor={CYAN} stopOpacity=".95" />
        </linearGradient>
        <pattern id="car-grid" width="20" height="20" patternUnits="userSpaceOnUse">
          <path d="M20 0 H0 V20" fill="none" stroke={BLUE} strokeOpacity=".12" />
        </pattern>
        <clipPath id="car-clip">
          <path d={body} />
        </clipPath>
      </defs>

      <rect x="0" y="0" width="520" height="220" fill="url(#car-grid)" />

      {/* road */}
      <line x1="0" x2="520" y1="180" y2="180" stroke={BLUE} strokeOpacity=".35" strokeWidth="1.5" />
      <line className="road-dash" x1="0" x2="520" y1="198" y2="198" stroke={CYAN} strokeOpacity=".45" strokeWidth="2" strokeDasharray="22 18" />

      <g className="car-bob">
        {/* wireframe body */}
        {/* static "ghost" wireframe: the car stays readable even if animations are throttled;
            the bright line-draw below traces over it */}
        <path d={body} fill={BLUE} fillOpacity=".08" stroke={CYAN} strokeOpacity=".35" strokeWidth="2" strokeLinejoin="round" />
        <path d="M206 100 L236 74 L278 74 L278 100 Z M290 74 L326 74 Q344 74 354 84 L372 100 L290 100 Z" fill={BLUE} fillOpacity=".12" stroke={BLUE} strokeOpacity=".5" strokeWidth="1.5" />
        <path className="car-draw" d={body} pathLength={1} fill="none" stroke={CYAN} strokeWidth="2" strokeLinejoin="round" />
        <path className="car-draw" d="M206 100 L236 74 L278 74 L278 100 Z" pathLength={1} fill="none" stroke={BLUE} strokeWidth="1.5" />
        <path className="car-draw" d="M290 74 L326 74 Q344 74 354 84 L372 100 L290 100 Z" pathLength={1} fill="none" stroke={BLUE} strokeWidth="1.5" />
        <path className="car-draw" d="M284 104 L284 148 M200 104 L196 148 M60 128 L470 120" pathLength={1} fill="none" stroke={BLUE} strokeOpacity=".6" strokeWidth="1" />
        {/* AXA brand stripe */}
        <path className="brand-stripe car-fill" d="M120 136 L470 124" stroke="#ff1721" strokeWidth="2.5" strokeLinecap="round" />
        {/* damage mark on the rear door */}
        <path className="car-fill" d="M300 116 l10 8 l-6 6 l12 6" fill="none" stroke="#ffa45c" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />

        {/* scan beam, clipped to the car */}
        <g clipPath="url(#car-clip)">
          <rect className="scan-beam" x="0" y="50" width="60" height="110" fill="url(#car-beam)" />
        </g>

        {/* wheels */}
        {[128, 398].map((cx) => (
          <g key={cx}>
            <circle cx={cx} cy="154" r="23" fill="#03061a" stroke={CYAN} strokeWidth="2" />
            <g className="car-wheel">
              <circle cx={cx} cy="154" r="10" fill="none" stroke={BLUE} strokeWidth="1.5" />
              <path d={`M${cx - 18} 154 H${cx + 18} M${cx} 136 V172`} stroke={BLUE} strokeWidth="1.5" />
            </g>
          </g>
        ))}
      </g>

      {/* damage framed, then turned into evidence */}
      <rect className="damage-box" x="290" y="106" width="42" height="40" rx="3" fill="rgb(255 164 92 / 14%)" stroke="#ffa45c" strokeWidth="1.5" strokeDasharray="4 3" />
      <g className="evidence-pop">
        <path d="M332 110 L376 44" stroke={CYAN} strokeWidth="1" strokeDasharray="3 3" />
        <rect x="370" y="24" width="138" height="30" rx="6" fill="#03061a" stroke={CYAN} strokeOpacity=".7" />
        <circle cx="385" cy="39" r="4" fill={CYAN} />
        <text x="396" y="43" fontSize="12" fontFamily="Cascadia Mono, Consolas, monospace" fill={CYAN}>
          preuve citée
        </text>
      </g>
    </svg>
  );
}
