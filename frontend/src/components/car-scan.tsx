/**
 * Animated hero scene: a car drives, its outline draws itself, a scan beam sweeps it,
 * the damaged area is framed and becomes a cited piece of evidence.
 * Pure SVG + CSS (globals.css: .car-*, .scan-beam, .damage-box, .evidence-pop);
 * the "line draw" idea comes from 21st.dev "Line Draw SVG" (pulkitxm).
 * Illustrative only: it shows the principle, it displays no claim data.
 * prefers-reduced-motion freezes it on its final, fully explained frame.
 */
export function CarScan({ className }: { className?: string }) {
  const body =
    "M38 150 L44 128 Q50 116 70 112 L150 104 L198 74 Q212 64 232 63 L328 63 Q350 63 364 75 L404 104 L452 110 Q478 114 482 134 L484 150 Z";
  return (
    <svg
      viewBox="0 0 520 210"
      role="img"
      aria-label="Illustration : une voiture est analysée, la zone endommagée est encadrée puis devient une preuve citée."
      className={className}
    >
      <defs>
        <linearGradient id="car-beam" x1="0" x2="1" y1="0" y2="0">
          <stop offset="0" stopColor="#67e0f0" stopOpacity="0" />
          <stop offset=".5" stopColor="#67e0f0" stopOpacity=".55" />
          <stop offset="1" stopColor="#67e0f0" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="car-body" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="#ffffff" stopOpacity=".95" />
          <stop offset="1" stopColor="#d9def7" stopOpacity=".9" />
        </linearGradient>
        <clipPath id="car-clip">
          <path d={body} />
        </clipPath>
      </defs>

      {/* road */}
      <line x1="0" x2="520" y1="178" y2="178" stroke="rgb(255 255 255 / 22%)" strokeWidth="2" />
      <line className="road-dash" x1="0" x2="520" y1="196" y2="196" stroke="rgb(255 255 255 / 35%)" strokeWidth="3" strokeDasharray="22 18" />

      <g className="car-bob">
        {/* body */}
        <path className="car-fill" d={body} fill="url(#car-body)" />
        <path className="car-draw" d={body} pathLength={1} fill="none" stroke="#ffffff" strokeWidth="3" strokeLinejoin="round" />
        {/* windows */}
        <path className="car-fill" d="M206 100 L236 74 L278 74 L278 100 Z" fill="#9fb3e6" />
        <path className="car-fill" d="M290 74 L326 74 Q344 74 354 84 L372 100 L290 100 Z" fill="#9fb3e6" />
        <path className="car-draw" d="M284 104 L284 146" pathLength={1} stroke="#00008f" strokeOpacity=".35" strokeWidth="2" />
        <path className="car-draw" d="M200 104 L196 146" pathLength={1} stroke="#00008f" strokeOpacity=".35" strokeWidth="2" />
        {/* AXA-like brand stripe on the flank */}
        <path className="brand-stripe car-fill" d="M120 132 L470 120" stroke="#ff1721" strokeWidth="4" strokeLinecap="round" />
        {/* damage mark on the rear door */}
        <path className="car-fill" d="M300 116 l10 8 l-6 6 l12 6" fill="none" stroke="#c2410c" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />

        {/* scan beam, clipped to the car */}
        <g clipPath="url(#car-clip)">
          <rect className="scan-beam" x="0" y="50" width="60" height="110" fill="url(#car-beam)" />
        </g>

        {/* wheels */}
        {[128, 398].map((cx) => (
          <g key={cx}>
            <circle cx={cx} cy="152" r="24" fill="#00005b" stroke="#ffffff" strokeWidth="3" />
            <g className="car-wheel">
              <circle cx={cx} cy="152" r="11" fill="#c9d1f2" />
              <path d={`M${cx - 11} 152 H${cx + 11} M${cx} 141 V163`} stroke="#00005b" strokeWidth="2.5" />
            </g>
          </g>
        ))}
      </g>

      {/* damage framed, then turned into evidence */}
      <rect className="damage-box" x="290" y="106" width="42" height="40" rx="4" fill="rgb(255 138 122 / 18%)" stroke="#ff8a7a" strokeWidth="2" strokeDasharray="5 3" />
      <g className="evidence-pop">
        <path d="M332 112 L372 40" stroke="#67e0f0" strokeWidth="1.5" strokeDasharray="3 3" />
        <rect x="372" y="22" width="132" height="34" rx="8" fill="#ffffff" />
        <circle cx="388" cy="39" r="5" fill="#0e7490" />
        <text x="400" y="43" fontSize="12" fontFamily="var(--font-plex-mono), monospace" fill="#0e7490">
          preuve citée
        </text>
      </g>
    </svg>
  );
}
