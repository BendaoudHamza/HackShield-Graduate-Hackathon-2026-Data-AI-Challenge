import type { AgentResult } from "@/lib/api/client";
import { KeyValue, Tone, ms } from "./ui";

const STATUS_TONE = { success: "covered", partial: "alert", failure: "excluded", skipped: "neutral" } as const;
const STATUS_LABEL = { success: "Réussi", partial: "Partiel", failure: "Échec", skipped: "Ignoré" } as const;

const ERROR_LABEL: Record<string, string> = {
  invalid_input: "Pièce invalide",
  low_quality: "Qualité insuffisante",
  extraction_failed: "Extraction impossible",
  citation_invalid: "Citation invalide",
  needs_human_review: "Revue humaine requise",
  timeout: "Délai dépassé",
  provider_unavailable: "Service indisponible",
  internal_error: "Erreur interne",
};

export function AgentStatus({ status }: { status: AgentResult["status"] }) {
  return <Tone tone={STATUS_TONE[status]}>{STATUS_LABEL[status]}</Tone>;
}

export function AgentMetrics({ result, engines }: { result: AgentResult; engines?: string[] }) {
  const m = result.metrics;
  const cost =
    m.estimated_cost_usd == null ? "inconnu (aucun prix configuré)" : m.estimated_cost_usd === 0 ? "0 $ (aucun appel payant)" : `${m.estimated_cost_usd.toFixed(4)} $`;
  return (
    <KeyValue
      items={[
        ["Statut", <AgentStatus key="s" status={result.status} />],
        ["Moteurs utilisés", engines?.length ? engines.join(", ") : "—"],
        ["Modèle LLM", m.model ?? "aucun"],
        ["Temps d'exécution", ms(m.latency_ms)],
        ["Tentatives", String(m.attempts ?? 1)],
        ["Jetons", m.prompt_tokens == null ? "—" : `${m.prompt_tokens} entrée / ${m.completion_tokens ?? 0} sortie`],
        ["Coût estimé", cost],
      ]}
    />
  );
}

export function AgentErrors({ result }: { result: AgentResult }) {
  if (!result.errors?.length) return null;
  return (
    <ul className="space-y-2">
      {result.errors.map((e, i) => (
        <li key={i} className="rounded-md border border-alert/30 bg-alert-tint px-3 py-2 text-sm">
          <span className="font-medium text-alert">{ERROR_LABEL[e.code] ?? e.code}</span>
          {e.retryable && <span className="ml-2 text-xs text-ink-faint">nouvelle tentative possible</span>}
          <p className="text-ink-soft">{e.message}</p>
        </li>
      ))}
    </ul>
  );
}
