/**
 * Status pill with a pulsing indicator.
 * Adapted from 21st.dev "Status" by diceui (https://21st.dev/@diceui/components/status):
 * rewritten without radix-ui / class-variance-authority and mapped to the VeriClaim
 * decision palette. The pulse only runs for live states; reduced motion disables it.
 */
import clsx from "clsx";

export type StatusVariant = "live" | "down" | "warning" | "checking" | "idle";

const VARIANT: Record<StatusVariant, { pill: string; dot: string; pulse: boolean }> = {
  live: { pill: "border-covered/25 bg-covered-tint text-covered", dot: "bg-covered", pulse: true },
  down: { pill: "border-excluded/25 bg-excluded-tint text-excluded", dot: "bg-excluded", pulse: false },
  warning: { pill: "border-alert/25 bg-alert-tint text-alert", dot: "bg-alert", pulse: true },
  checking: { pill: "border-evidence/25 bg-evidence-tint text-evidence", dot: "bg-evidence", pulse: true },
  idle: { pill: "border-line-strong bg-paper text-ink-faint", dot: "bg-ink-faint", pulse: false },
};

export function Status({ variant, children, className }: { variant: StatusVariant; children: React.ReactNode; className?: string }) {
  const v = VARIANT[variant];
  return (
    <span
      data-variant={variant}
      className={clsx(
        "inline-flex w-fit shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-1 text-xs font-medium leading-none",
        v.pill,
        className,
      )}
    >
      <span aria-hidden className={clsx("relative flex size-2 shrink-0 rounded-full", v.dot)}>
        {v.pulse && <span className={clsx("absolute inset-0 animate-ping rounded-full opacity-60", v.dot)} />}
      </span>
      {children}
    </span>
  );
}

/** One row of a service list: name, short detail, status pill. */
export function StatusRow({
  name,
  detail,
  variant,
  label,
}: {
  name: string;
  detail: React.ReactNode;
  variant: StatusVariant;
  label: string;
}) {
  return (
    <li className="flex items-center justify-between gap-3 px-4 py-3">
      <span className="min-w-0">
        <span className="block text-sm font-medium text-ink">{name}</span>
        <span className="block truncate text-xs text-ink-faint">{detail}</span>
      </span>
      <Status variant={variant}>{label}</Status>
    </li>
  );
}
