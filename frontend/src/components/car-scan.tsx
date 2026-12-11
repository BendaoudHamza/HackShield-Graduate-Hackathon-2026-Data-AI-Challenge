/**
 * Hero scene of the vehicle scanner: a realistic SUV in side view (original drawing,
 * metallic body, glass, alloy wheels, LED lights) drives on a grid; a scan beam sweeps it,
 * the damaged area on the front door is framed and becomes a cited piece of evidence.
 * Pure SVG + CSS (globals.css: .car-*, .scan-beam, .damage-box, .evidence-pop).
 * Illustrative only: it shows the principle and displays no claim data.
 * prefers-reduced-motion freezes it on its final, fully explained frame.
 */
const CYAN = "#22d3ee";
const BLUE = "#7b8cff";

const BODY =
  "M40 160 Q32 150 33 132 Q34 112 46 104 L172 95 Q184 93 192 86 L220 60 Q227 55 240 55 L404 54 Q430 54 446 60 Q460 66 466 84 L476 128 Q480 152 470 160 L432 160 A40 40 0 0 0 352 160 L172 160 A40 40 0 0 0 92 160 Z";

function Wheel({ cx }: { cx: number }) {
  return (
    <g>
      <circle cx={cx} cy="160" r="31" fill="#07090f" />
      <circle cx={cx} cy="160" r="30" fill="none" stroke="#2a3142" strokeWidth="2" />
      <g className="car-wheel">
        <circle cx={cx} cy="160" r="21" fill="url(#car-rim)" />
        {[0, 72, 144, 216, 288].map((a) => (
          <path
            key={a}
            d={`M${cx - 3} 160 L${cx - 2.2} ${160 - 19} L${cx + 2.2} ${160 - 19} L${cx + 3} 160 Z`}
            fill="#0b0e16"
            opacity=".55"
            transform={`rotate(${a + 36} ${cx} 160)`}
          />
        ))}
        <circle cx={cx} cy="160" r="13" fill="none" stroke="#c9d1e0" strokeOpacity=".35" />
        <circle cx={cx} cy="160" r="5" fill="#1b2130" stroke="#d6dde9" strokeOpacity=".7" />
      </g>
      {/* brake caliper (does not spin) */}
      <path d={`M${cx + 10} ${160 - 15} a17 17 0 0 1 7 10`} stroke="#e3000a" strokeWidth="3" strokeLinecap="round" fill="none" />
    </g>
  );
}

export function CarScan({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 520 220"
      role="img"
      aria-label="Illustration : un véhicule est scanné, la zone endommagée de la portière avant est encadrée puis devient une preuve citée."
      className={className}
    >
      <defs>
        <linearGradient id="car-body" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="#c3cbdb" />
          <stop offset=".28" stopColor="#7f8aa1" />
          <stop offset=".55" stopColor="#3d4659" />
          <stop offset="1" stopColor="#141924" />
        </linearGradient>
        <linearGradient id="car-sheen" x1="0" x2="1" y1="0" y2="0">
          <stop offset="0" stopColor="#ffffff" stopOpacity="0" />
          <stop offset=".45" stopColor="#ffffff" stopOpacity=".55" />
          <stop offset="1" stopColor="#ffffff" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="car-glass" x1="0" x2="1" y1="0" y2="1">
          <stop offset="0" stopColor="#1d2b4f" />
          <stop offset=".5" stopColor="#0a1022" />
          <stop offset="1" stopColor="#05070f" />
        </linearGradient>
        <linearGradient id="car-glass-reflect" x1="0" x2="1" y1="0" y2="0">
          <stop offset="0" stopColor="#9fe8f7" stopOpacity="0" />
          <stop offset=".5" stopColor="#9fe8f7" stopOpacity=".28" />
          <stop offset="1" stopColor="#9fe8f7" stopOpacity="0" />
        </linearGradient>
        <radialGradient id="car-rim" cx=".4" cy=".35" r=".75">
          <stop offset="0" stopColor="#f2f5fa" />
          <stop offset=".55" stopColor="#9aa4b6" />
          <stop offset="1" stopColor="#3a4254" />
        </radialGradient>
        <linearGradient id="car-beam" x1="0" x2="1" y1="0" y2="0">
          <stop offset="0" stopColor={CYAN} stopOpacity="0" />
          <stop offset=".85" stopColor={CYAN} stopOpacity=".35" />
          <stop offset="1" stopColor={CYAN} stopOpacity=".95" />
        </linearGradient>
        <filter id="car-glow" x="-50%" y="-50%" width="200%" height="200%">
          <feGaussianBlur stdDeviation="3" />
        </filter>
        <filter id="car-shadow" x="-20%" y="-200%" width="140%" height="500%">
          <feGaussianBlur stdDeviation="6" />
        </filter>
        <pattern id="car-grid" width="20" height="20" patternUnits="userSpaceOnUse">
          <path d="M20 0 H0 V20" fill="none" stroke={BLUE} strokeOpacity=".12" />
        </pattern>
        <clipPath id="car-clip">
          <path d={BODY} />
        </clipPath>
      </defs>

      <rect x="0" y="0" width="520" height="220" fill="url(#car-grid)" />

      {/* road */}
      <line x1="0" x2="520" y1="192" y2="192" stroke={BLUE} strokeOpacity=".35" strokeWidth="1.5" />
      <line className="road-dash" x1="0" x2="520" y1="206" y2="206" stroke={CYAN} strokeOpacity=".45" strokeWidth="2" strokeDasharray="22 18" />

      <g className="car-bob">
        {/* ground shadow */}
        <ellipse cx="258" cy="188" rx="236" ry="7" fill="#000" opacity=".65" filter="url(#car-shadow)" />

        {/* roof rails */}
        <path d="M246 50 L420 49" stroke="#aab3c4" strokeWidth="3" strokeLinecap="round" />
        <path d="M256 50 v5 M408 49 v5" stroke="#6b7488" strokeWidth="3" />

        {/* body */}
        <path d={BODY} fill="url(#car-body)" stroke="#d7deea" strokeOpacity=".35" strokeWidth="1" strokeLinejoin="round" />
        {/* shoulder highlight, lower cladding and scan beam, clipped to the body */}
        <g clipPath="url(#car-clip)">
          <path d="M50 108 Q250 92 470 96 L470 104 Q250 100 50 116 Z" fill="url(#car-sheen)" opacity=".75" />
          <rect x="28" y="140" width="460" height="24" fill="#0c0f18" opacity=".92" />
          <rect className="scan-beam" x="0" y="40" width="60" height="125" fill="url(#car-beam)" />
        </g>
        {/* black fender flares */}
        <path d="M86 160 A46 46 0 0 1 178 160 M346 160 A46 46 0 0 1 438 160" stroke="#0c0f18" strokeWidth="7" fill="none" />

        {/* glasshouse */}
        <path d="M200 92 L226 64 Q232 60 242 60 L296 60 L296 92 Z" fill="url(#car-glass)" />
        <path d="M307 60 L376 60 L376 92 L307 92 Z" fill="url(#car-glass)" />
        <path d="M386 60 L418 60 Q436 61 446 68 Q452 77 454 92 L386 92 Z" fill="url(#car-glass)" />
        <path d="M208 89 L232 64 L256 63 L226 90 Z" fill="url(#car-glass-reflect)" />
        <path d="M316 90 L344 61 L360 61 L332 90 Z" fill="url(#car-glass-reflect)" />
        {/* pillars and chrome belt line */}
        <path d="M296 59 h11 v33 h-11 Z M376 59 h10 v33 h-10 Z" fill="#05070d" />
        <path d="M192 95 L458 95" stroke="#dfe5ef" strokeOpacity=".55" strokeWidth="1.5" />

        {/* door seams, handles, mirror */}
        <path d="M190 95 Q186 120 188 140 M302 95 L302 140 M381 95 Q386 112 380 126" stroke="#0b0e16" strokeOpacity=".7" strokeWidth="1.2" fill="none" />
        <rect x="266" y="102" width="18" height="4" rx="2" fill="#d5dbe6" opacity=".8" />
        <rect x="346" y="102" width="18" height="4" rx="2" fill="#d5dbe6" opacity=".8" />
        <path d="M194 86 Q189 76 200 75 L209 78 L207 88 Z" fill="#2a3142" stroke="#9aa4b6" strokeOpacity=".5" />

        {/* grille, LED headlight and tail light */}
        <path d="M34 122 L66 119 L66 140 L36 143 Z" fill="#0a0d15" stroke="#aab3c4" strokeOpacity=".5" />
        <path d="M38 127 L64 125 M38 132 L64 130 M38 137 L64 135" stroke="#aab3c4" strokeOpacity=".45" />
        <path d="M37 110 L84 104 L88 113 L40 119 Z" fill={CYAN} opacity=".55" filter="url(#car-glow)" />
        <path d="M37 110 L84 104 L88 113 L40 119 Z" fill="#e8fbff" stroke={CYAN} strokeWidth="1" />
        <path d="M44 114 L84 109" stroke={CYAN} strokeWidth="1.5" />
        <path d="M462 72 L470 88 L473 108 L465 92 Z" fill="#ff2d3a" filter="url(#car-glow)" />
        <path d="M462 72 L470 88 L473 108 L465 92 Z" fill="#ff4d58" />
        {/* AXA red accent */}
        <path className="brand-stripe car-fill" d="M180 134 L346 132" stroke="#e3000a" strokeWidth="2" strokeLinecap="round" />

        {/* dent on the front door */}
        <path className="car-fill" d="M244 116 q8 -6 14 2 q6 8 14 2" fill="none" stroke="#f6b26b" strokeWidth="2.2" strokeLinecap="round" />

        <Wheel cx={132} />
        <Wheel cx={392} />
      </g>

      {/* damage framed, then turned into evidence */}
      <rect className="damage-box" x="230" y="100" width="58" height="32" rx="3" fill="rgb(246 178 107 / 14%)" stroke="#f6b26b" strokeWidth="1.5" strokeDasharray="4 3" />
      <g className="evidence-pop">
        <path d="M288 102 L372 46" stroke={CYAN} strokeWidth="1" strokeDasharray="3 3" />
        <rect x="366" y="22" width="142" height="30" rx="15" fill="#00005b" stroke={CYAN} strokeOpacity=".7" />
        <circle cx="382" cy="37" r="4" fill={CYAN} />
        <text x="393" y="41" fontSize="12" fontFamily="Cascadia Mono, Consolas, monospace" fill={CYAN}>
          preuve citée
        </text>
      </g>
    </svg>
  );
}

/**
 * Photographic variant of the scanner (hero of the dashboard), after the user's reference:
 * an optical-sensor frame, a sweeping scan line and two detection frames on the front
 * left wing and door. Illustrative only: no score is shown, the frames are not a result.
 * Photo: Hyundai Motor Group, Pexels (free licence), cropped to 16:9; the dent and the
 * scratches are painted on it for the demo (illustration of a claim, not a real vehicle).
 */
export function ScannerPhoto({ className }: { className?: string }) {
  // frames placed on the damage painted on the photo (dent on the wing, scratches on the door)
  const zones = [
    { label: "enfoncement · aile av. g.", left: "10.5%", top: "29.5%", width: "8.5%", height: "10.5%", delay: "0s", below: false },
    { label: "rayures · portière av. g.", left: "20.8%", top: "37%", width: "13%", height: "11.5%", delay: ".6s", below: true },
  ];
  return (
    <figure className={className}>
      <div className="relative overflow-hidden rounded-[12px] border border-cyan-neon/35 shadow-[0_0_30px_-10px_rgb(34_211_238/60%)]">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src="/images/scanner-car.jpg"
          alt="Berline sombre en studio, accidentée : enfoncement sur l'aile avant gauche et rayures sur la portière avant gauche, encadrés par le capteur optique."
          width={1200}
          height={675}
          className="block h-auto w-full"
        />
        {/* cool tint and vignette so the photo sits in the navy scanner */}
        <span aria-hidden className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_center,transparent_45%,rgb(0_0_40/55%))] mix-blend-multiply" />
        <span aria-hidden className="pointer-events-none absolute inset-0 bg-[linear-gradient(180deg,rgb(34_211_238/10%),transparent_40%,rgb(0_0_143/18%))]" />
        {/* sensor corners */}
        {["left-2 top-2 border-l-2 border-t-2", "right-2 top-2 border-r-2 border-t-2", "bottom-2 left-2 border-b-2 border-l-2", "bottom-2 right-2 border-b-2 border-r-2"].map((c) => (
          <span key={c} aria-hidden className={`pointer-events-none absolute size-4 border-cyan-neon/80 ${c}`} />
        ))}
        {/* detection frames */}
        {zones.map((z) => (
          <span
            key={z.label}
            aria-hidden
            className="damage-box pointer-events-none absolute rounded-[4px] border border-[#f6b26b] bg-[#f6b26b]/10"
            style={{ left: z.left, top: z.top, width: z.width, height: z.height, animationDelay: z.delay }}
          >
            <span className={`absolute ${z.below ? "-bottom-5" : "-top-5"} left-0 whitespace-nowrap rounded-[3px] bg-[#07090f]/85 px-1.5 py-0.5 font-mono text-[0.56rem] uppercase tracking-[0.08em] text-[#f6b26b]`}>
              {z.label}
            </span>
          </span>
        ))}
        <span aria-hidden className="scan-line pointer-events-none absolute inset-x-0 h-0.5 bg-[linear-gradient(90deg,transparent,#22d3ee,transparent)] shadow-[0_0_12px_#22d3ee]" />
      </div>
      <figcaption className="mt-1.5 text-right font-mono text-[0.55rem] text-white/45">photo : Hyundai Motor Group · Pexels</figcaption>
    </figure>
  );
}
