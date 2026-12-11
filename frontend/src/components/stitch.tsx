/**
 * Building blocks of the Google Stitch prototype "VeriClaim AI DeepVision"
 * (AXA navy hero banners, white cards on a 12-column grid, pill filters).
 * Purely presentational: every value shown comes from the page's API queries.
 */
import clsx from "clsx";
import type { LucideIcon } from "lucide-react";

/** Navy → electric-blue banner with the AXA red stripe and a faint evidence network. */
export function Hero({
  eyebrow,
  title,
  intro,
  live,
  actions,
  metrics,
  aside,
  children,
}: {
  eyebrow: string;
  title: React.ReactNode;
  intro?: React.ReactNode;
  /** small pill under the eyebrow (state of the data shown) */
  live?: React.ReactNode;
  actions?: React.ReactNode;
  metrics?: { label: string; value: React.ReactNode; hint?: React.ReactNode }[];
  aside?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <section className="glass-axa reveal relative mb-6 overflow-hidden rounded-[20px] text-white">
      <HeroNetwork />
      <div className={clsx("relative grid gap-6 p-6 sm:p-8", aside && "lg:grid-cols-12")}>
        <div className={clsx("min-w-0", aside && "lg:col-span-7")}>
          <p className="flex flex-wrap items-center gap-2 font-mono text-[0.68rem] uppercase tracking-[0.14em] text-white/75">
            <span aria-hidden className="h-3 w-1 rounded-full bg-axa-red" />
            {eyebrow}
          </p>
          {live && <div className="mt-3">{live}</div>}
          <h1 className="mt-3 text-[2rem] font-semibold leading-[1.1] tracking-[-0.015em] text-white sm:text-[2.5rem]">{title}</h1>
          {intro && <p className="mt-3 max-w-2xl text-[0.95rem] leading-relaxed text-white/80">{intro}</p>}
          {actions && <div className="mt-5 flex flex-wrap gap-3">{actions}</div>}
          {metrics && metrics.length > 0 && (
            <dl className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
              {metrics.map((m) => (
                <div key={m.label} className="rounded-[12px] border border-white/15 bg-white/[0.08] px-3 py-2.5 backdrop-blur-sm">
                  <dt className="font-mono text-[0.62rem] uppercase tracking-[0.12em] text-white/65">{m.label}</dt>
                  <dd className="mt-1 font-[family-name:var(--font-display)] text-[1.35rem] font-bold leading-none tabular-nums text-white">{m.value}</dd>
                  {m.hint && <dd className="mt-1 text-[0.7rem] text-white/65">{m.hint}</dd>}
                </div>
              ))}
            </dl>
          )}
          {children}
        </div>
        {aside && <div className="min-w-0 lg:col-span-5">{aside}</div>}
      </div>
    </section>
  );
}

function HeroNetwork() {
  return (
    <svg aria-hidden viewBox="0 0 1200 320" preserveAspectRatio="none" className="pointer-events-none absolute inset-0 h-full w-full opacity-[0.18]">
      <g fill="none" strokeWidth="1.2" className="flow-dash">
        <path d="M60 70 L320 150 L620 80 L920 200 L1180 120" stroke="#00b4d8" />
        <path d="M120 260 L420 210 L700 260 L1000 170" stroke="#a5b4fc" />
      </g>
      {[[60, 70], [320, 150], [620, 80], [920, 200], [1180, 120], [420, 210], [700, 260]].map(([x, y]) => (
        <circle key={`${x}-${y}`} cx={x} cy={y} r="4" fill="#ffffff" />
      ))}
    </svg>
  );
}

/** Pill on the navy hero (white text). */
export function HeroPill({ tone = "live", children }: { tone?: "live" | "warn" | "down" | "info"; children: React.ReactNode }) {
  const dot = { live: "bg-[#5eead4]", warn: "bg-[#fbbf24]", down: "bg-[#fda4af]", info: "bg-[#93c5fd]" }[tone];
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-white/20 bg-white/10 px-2.5 py-1 text-[0.72rem] font-medium text-white">
      <span aria-hidden className={clsx("size-1.5 rounded-full", dot, tone === "live" && "animate-pulse")} />
      {children}
    </span>
  );
}

/** White card of the prototype, with an optional icon well and header aside. */
export function Card({
  title,
  icon: Icon,
  aside,
  children,
  className,
  bodyClassName,
  id,
  delay = 0,
}: {
  title?: React.ReactNode;
  icon?: LucideIcon;
  aside?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  bodyClassName?: string;
  id?: string;
  /** reveal order, in steps of 60 ms */
  delay?: number;
}) {
  return (
    <section id={id} className={clsx("glass reveal min-w-0 rounded-[18px]", className)} style={delay ? { animationDelay: `${delay * 60}ms` } : undefined}>
      {title && (
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3.5">
          <h2 className="flex items-center gap-2.5 text-[1rem] font-semibold text-axa">
            {Icon && (
              <span aria-hidden className="grid size-7 place-items-center rounded-full border border-evidence/25 bg-evidence-tint text-evidence">
                <Icon className="size-[15px]" />
              </span>
            )}
            {title}
          </h2>
          {aside && <div className="text-sm text-ink-faint">{aside}</div>}
        </header>
      )}
      <div className={clsx("p-5", bodyClassName)}>{children}</div>
    </section>
  );
}

/** Row of pill filters (the prototype's "Toutes / Critiques / Modérées" buttons). */
export function Pills<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: { id: T; label: string; count?: number }[];
  value: T;
  onChange: (v: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-1.5">
      {options.map((o) => {
        const on = o.id === value;
        return (
          <button
            key={o.id}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(o.id)}
            className={clsx(
              "inline-flex items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-[0.82rem] font-medium transition-colors duration-150",
              on ? "border-evidence bg-evidence text-[#04121a] shadow-[0_0_18px_-4px_rgb(34_211_238/70%)]" : "border-line-strong/70 bg-paper text-ink-soft hover:border-evidence/50 hover:text-ink",
            )}
          >
            {o.label}
            {o.count !== undefined && (
              <span className={clsx("rounded-full px-1.5 font-mono text-[0.66rem] tabular-nums", on ? "bg-black/15" : "bg-panel")}>{o.count}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}

/** Small labelled figure used inside cards. */
export function Stat({ label, value, tone = "ink", hint }: { label: string; value: React.ReactNode; tone?: "ink" | "covered" | "alert" | "excluded" | "evidence" | "axa"; hint?: React.ReactNode }) {
  const color = { ink: "text-ink", covered: "text-covered", alert: "text-alert", excluded: "text-excluded", evidence: "text-evidence", axa: "text-axa" }[tone];
  return (
    <div className="min-w-0 rounded-[12px] border border-line bg-paper/60 px-3 py-2.5">
      <p className="font-mono text-[0.62rem] uppercase tracking-[0.1em] text-ink-faint">{label}</p>
      <p className={clsx("mt-1 font-[family-name:var(--font-display)] text-[1.25rem] font-bold leading-tight tabular-nums", color)}>{value}</p>
      {hint && <p className="mt-0.5 text-[0.72rem] text-ink-faint">{hint}</p>}
    </div>
  );
}

/** Thin horizontal gauge (confidence, risk indicator). */
export function Meter({ value, tone = "evidence", label }: { value: number; tone?: "evidence" | "covered" | "alert" | "excluded"; label: string }) {
  const color = { evidence: "bg-evidence", covered: "bg-covered", alert: "bg-alert", excluded: "bg-excluded" }[tone];
  const pct = Math.max(0, Math.min(100, Math.round(value * 100)));
  return (
    <span role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} className="inline-block h-1.5 w-20 overflow-hidden rounded-full bg-line align-middle">
      <span className={clsx("grow-x block h-full rounded-full", color)} style={{ width: `${pct}%` }} />
    </span>
  );
}
