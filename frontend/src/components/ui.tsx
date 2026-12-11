import clsx from "clsx";
import { AlertTriangle, CloudOff, Construction, Loader2, SearchX, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { Hero } from "@/components/stitch";
import { ApiError, type ClaimState } from "@/lib/api/client";

/** Page banner of the Stitch prototype: navy gradient hero. Actions sit on a white strip so links keep their colours. */
export function PageHeader({
  title,
  intro,
  actions,
  eyebrow = "VeriClaim AI · DeepVision",
  metrics,
  aside,
}: {
  title: string;
  intro?: string;
  actions?: React.ReactNode;
  eyebrow?: string;
  metrics?: { label: string; value: React.ReactNode; hint?: React.ReactNode }[];
  aside?: React.ReactNode;
}) {
  return (
    <Hero
      eyebrow={eyebrow}
      title={title}
      intro={intro}
      metrics={metrics}
      aside={aside}
      actions={actions ? <div className="rounded-full border border-white/15 bg-night/50 px-4 py-2 text-ink backdrop-blur">{actions}</div> : undefined}
    />
  );
}

export function Panel({
  title,
  aside,
  children,
  className,
}: {
  title?: string;
  aside?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={clsx("glass rounded-[16px]", className)}>
      {title && (
        <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-3">
          <h2 className="text-[1rem] font-semibold text-axa">{title}</h2>
          {aside && <div className="text-sm text-ink-faint">{aside}</div>}
        </div>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

export function Button({
  variant = "primary",
  className,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "danger" }) {
  return (
    <button
      {...props}
      className={clsx(
        "inline-flex items-center justify-center gap-2 rounded-full px-5 py-2 text-sm font-semibold transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-50",
        variant === "primary" && "border border-axa-sky bg-[linear-gradient(135deg,#00008f,#3d5afe)] text-white shadow-[0_8px_24px_-12px_rgb(61_90_254/80%)] hover:brightness-110",
        variant === "secondary" && "border border-line-strong bg-panel text-ink hover:bg-paper",
        variant === "danger" && "bg-excluded text-white hover:opacity-90",
        className,
      )}
    />
  );
}

/** Evidence ids are the backbone of traceability: always cyan, always the same shape. */
export function EvidenceChip({ id, href, title }: { id: string; href?: string; title?: string }) {
  const cls =
    "inline-flex items-center rounded-[var(--radius-chip)] border border-evidence/30 bg-evidence-tint px-1.5 py-0.5 font-mono text-[0.78rem] text-evidence";
  return href ? (
    <Link href={href} className={clsx(cls, "hover:border-evidence")} title={title}>
      {id}
    </Link>
  ) : (
    <span className={cls} title={title}>
      {id}
    </span>
  );
}

const STATE_LABEL: Record<ClaimState, string> = {
  created: "Créé",
  processing: "En traitement",
  completed: "Traité",
  failed: "Échec",
  needs_human_review: "Revue humaine",
  fraud_review: "Revue fraude",
  cancelled: "Annulé",
};

const STATE_TONE: Record<ClaimState, string> = {
  created: "border-line-strong text-ink-soft",
  processing: "border-evidence/40 text-evidence bg-evidence-tint",
  completed: "border-covered/40 text-covered bg-covered-tint",
  failed: "border-excluded/40 text-excluded bg-excluded-tint",
  needs_human_review: "border-alert/40 text-alert bg-alert-tint",
  fraud_review: "border-alert/60 text-alert bg-alert-tint",
  cancelled: "border-line-strong text-ink-faint",
};

export function StateBadge({ state }: { state: ClaimState }) {
  return (
    <span className={clsx("inline-flex rounded-full border px-2.5 py-0.5 text-xs font-medium", STATE_TONE[state])}>
      {STATE_LABEL[state]}
    </span>
  );
}

export function Tone({ tone, children }: { tone: "covered" | "alert" | "excluded" | "neutral" | "evidence"; children: React.ReactNode }) {
  return (
    <span
      className={clsx(
        "inline-flex rounded-full border px-2.5 py-0.5 text-xs font-medium",
        tone === "covered" && "border-covered/40 bg-covered-tint text-covered",
        tone === "alert" && "border-alert/40 bg-alert-tint text-alert",
        tone === "excluded" && "border-excluded/40 bg-excluded-tint text-excluded",
        tone === "evidence" && "border-evidence/40 bg-evidence-tint text-evidence",
        tone === "neutral" && "border-line-strong text-ink-soft",
      )}
    >
      {children}
    </span>
  );
}

export function Loading({ label = "Chargement" }: { label?: string }) {
  return (
    <p className="flex items-center gap-2 text-sm text-ink-faint" role="status">
      <Loader2 className="size-4 animate-spin" aria-hidden /> {label}…
    </p>
  );
}

/** Explains why data is missing and what to do; never shows placeholder data instead. */
export function ApiNotice({ error, what }: { error: unknown; what: string }) {
  const e = error instanceof ApiError ? error : new ApiError("server", null, String(error));
  const content = {
    offline: {
      icon: CloudOff,
      title: "Serveur injoignable",
      text: `Impossible de charger ${what}. Démarrez l'API VeriClaim (port 8000), puis rechargez la page.`,
    },
    core_missing: {
      icon: Construction,
      title: "API de décision non démarrée",
      text: `Seul le serveur d'analyse multimodale tourne pour l'instant. ${what[0].toUpperCase()}${what.slice(1)} dépend de l'API de décision (création des dossiers, preuves, décision), qui n'est pas encore lancée sur cette machine. Rien n'a été enregistré.`,
    },
    not_implemented: {
      icon: Construction,
      title: "Pas encore disponible",
      text: `Le backend déclare cette fonction dans son contrat, mais ne la fournit pas encore (HTTP 501). Aucune donnée n'est affichée pour ${what}.`,
    },
    not_found: {
      icon: SearchX,
      title: "Introuvable",
      text: `Le serveur ne connaît pas ${what} (HTTP 404). Vérifiez l'identifiant, ou que le serveur démarré expose bien cette route.`,
    },
    rejected: { icon: ShieldAlert, title: "Requête refusée", text: e.message },
    server: { icon: AlertTriangle, title: "Erreur du serveur", text: `${e.message}. L'erreur est tracée côté backend.` },
  }[e.kind];
  const Icon = content.icon;
  return (
    <div
      role="status"
      className={clsx(
        "flex gap-3 rounded-md border px-4 py-3 text-sm",
        e.kind === "rejected" || e.kind === "server" ? "border-excluded/30 bg-excluded-tint" : "border-line bg-paper",
      )}
    >
      <Icon className="mt-0.5 size-4 shrink-0 text-ink-soft" aria-hidden />
      <div>
        <p className="font-medium text-ink">{content.title}</p>
        <p className="text-ink-soft">{content.text}</p>
      </div>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-md border border-dashed border-line-strong px-5 py-8 text-center">
      <p className="font-medium text-ink">{title}</p>
      {children && <div className="mt-1 text-sm text-ink-soft">{children}</div>}
    </div>
  );
}

export function KeyValue({ items }: { items: [string, React.ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[minmax(8rem,auto)_minmax(0,1fr)] gap-x-6 gap-y-2 text-sm">
      {items.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-ink-faint">{k}</dt>
          <dd className="min-w-0 text-ink [overflow-wrap:anywhere]">{v ?? <span className="text-ink-faint">non renseigné</span>}</dd>
        </div>
      ))}
    </dl>
  );
}

export const pct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 100)} %`);
export const ms = (v: number | null | undefined) =>
  v == null ? "—" : v < 1000 ? `${Math.round(v)} ms` : `${(v / 1000).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} s`;
