"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import Link from "next/link";
import { useState } from "react";
import { DECISION, DecisionView, EvidenceList, ROUTE } from "@/components/claim-views";
import { ApiNotice, Button, Empty, Loading, PageHeader, Tone, pct } from "@/components/ui";
import { Card, Stat } from "@/components/stitch";
import { Bot, ClipboardList, Fingerprint, Gavel, History, Inbox } from "lucide-react";
import { api, reviewIdentity, type DecisionResult, type ReviewQueueItem } from "@/lib/api/client";
import { FrText } from "@/components/fr-text";

const fmt = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" });
const ACTION_LABEL = { confirm: "Décision confirmée", override: "Décision modifiée", request_documents: "Pièces demandées" } as const;

/** Fraud review first, then the strongest explained risk signal, then the oldest. */
function priority(item: ReviewQueueItem) {
  const maxSignal = Math.max(0, ...(item.fraud_signals ?? []).map((s) => s.contribution));
  return (item.route === "fraud_review" ? 2 : 1) + maxSignal;
}

type Action = "confirm" | "override" | "request_documents";

function ReviewForm({ item, decision }: { item: ReviewQueueItem; decision: DecisionResult | undefined }) {
  const qc = useQueryClient();
  const [action, setAction] = useState<Action>("confirm");
  // the server imposes this identity on every review action; it is shown, not typed
  const identity = useQuery({ queryKey: ["review-identity"], queryFn: reviewIdentity, staleTime: Infinity });
  const reviewer = identity.data?.reviewer_id ?? "";
  const [reason, setReason] = useState("");
  const [override, setOverride] = useState<{ decision: DecisionResult["decision"]; eligible: string }>({
    decision: decision?.decision ?? "undetermined",
    eligible: decision?.eligible_amount_eur?.toString() ?? "",
  });
  const [docs, setDocs] = useState("");
  const submit = useMutation({
    mutationFn: async () => {
      if (action === "request_documents") {
        return api.requestDocuments(item.claim_id, {
          reviewer_id: reviewer.trim(),
          reason: reason.trim(),
          requested_documents: docs.split("\n").map((d) => d.trim()).filter(Boolean),
        });
      }
      if (!decision) throw new Error("Décision initiale introuvable");
      const after: DecisionResult =
        action === "confirm"
          ? decision
          : {
              ...decision,
              decision: override.decision,
              route: "human_review",
              needs_human_review: false,
              eligible_amount_eur: override.eligible === "" ? null : Number(override.eligible),
              explanation: `Décision modifiée par un gestionnaire : ${reason.trim()}`,
            };
      return api.submitDecision(item.claim_id, { reviewer_id: reviewer.trim(), reason: reason.trim(), decision: after });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["reviews"] });
      qc.invalidateQueries({ queryKey: ["review-history"] });
    },
  });

  const needsDecision = action !== "request_documents";
  const valid =
    identity.data?.configured && reviewer && reason.trim().length >= 5 && (!needsDecision || decision) && (action !== "request_documents" || docs.trim());
  const field = "mt-1 w-full rounded-[10px] border border-line-strong/70 bg-paper px-3 py-2 text-sm text-ink focus:border-evidence focus:bg-panel focus:outline-none";

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (valid) submit.mutate();
      }}
      className="space-y-4"
    >
      <fieldset>
        <legend className="text-sm text-ink-soft">Action</legend>
        <div className="mt-2 grid gap-2">
          {(
            [
              ["confirm", "Confirmer la décision", "La décision proposée devient définitive."],
              ["override", "Modifier la décision", "Vous fixez une autre issue ou un autre montant."],
              ["request_documents", "Demander des pièces", "Le dossier reste en revue en attendant les pièces."],
            ] as const
          ).map(([v, l, hint]) => (
            <label
              key={v}
              className={clsx(
                "flex cursor-pointer items-start gap-3 rounded-[12px] border px-3.5 py-3 text-sm transition-colors duration-150",
                action === v ? "border-axa bg-axa-mist/60" : "border-line-strong/70 hover:border-axa/40 hover:bg-paper",
              )}
            >
              <input type="radio" name="action" value={v} checked={action === v} onChange={() => setAction(v)} className="mt-0.5 accent-[#00008f]" />
              <span>
                <span className={clsx("block font-medium", action === v ? "text-axa" : "text-ink")}>{l}</span>
                <span className="block text-xs text-ink-faint">{hint}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      {action === "override" && (
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-sm text-ink-soft">
            Nouvelle décision
            <select className={field} value={override.decision} onChange={(e) => setOverride({ ...override, decision: e.target.value as DecisionResult["decision"] })}>
              {Object.entries(DECISION).map(([k, v]) => (
                <option key={k} value={k}>
                  {v.label}
                </option>
              ))}
            </select>
          </label>
          <label className="block text-sm text-ink-soft">
            Montant éligible (EUR)
            <input inputMode="decimal" className={field} value={override.eligible} onChange={(e) => setOverride({ ...override, eligible: e.target.value })} />
          </label>
        </div>
      )}
      {action === "request_documents" && (
        <label className="block text-sm text-ink-soft">
          Pièces demandées (une par ligne)
          <textarea rows={3} className={field} value={docs} onChange={(e) => setDocs(e.target.value)} placeholder="Devis de réparation détaillé" />
        </label>
      )}
      <p className="text-sm text-ink-soft">
        Gestionnaire : <span className="font-mono text-ink">{reviewer || "…"}</span>
        <span className="block text-xs text-ink-faint">Identité fixée par le serveur de l&apos;interface, qui détient seul le jeton de revue.</span>
      </p>
      {identity.data && !identity.data.configured && (
        <p className="text-sm text-alert" role="alert">Le jeton de revue n&apos;est pas configuré sur le serveur : aucune action ne peut être enregistrée.</p>
      )}
      <label className="block text-sm text-ink-soft">
        Motif (obligatoire, conservé dans l&apos;historique)
        <textarea rows={3} className={field} value={reason} onChange={(e) => setReason(e.target.value)} />
      </label>
      {needsDecision && !decision && (
        <p className="text-sm text-alert">La décision initiale n&apos;est pas disponible : seule une demande de pièces est possible.</p>
      )}
      {submit.isError && <ApiNotice error={submit.error} what="l'enregistrement de cette action" />}
      {submit.isSuccess && (
        <p className="rounded-md border border-covered/30 bg-covered-tint px-3 py-2 text-sm text-covered" role="status">
          {ACTION_LABEL[action]} et enregistrée ({submit.data.review_id}).
        </p>
      )}
      <Button type="submit" disabled={!valid || submit.isPending}>
        {submit.isPending ? "Enregistrement…" : action === "confirm" ? "Confirmer" : action === "override" ? "Enregistrer la modification" : "Envoyer la demande"}
      </Button>
    </form>
  );
}

function ReviewDetail({ item, history }: { item: ReviewQueueItem; history: React.ReactNode }) {
  const decision = useQuery({ queryKey: ["decision", item.claim_id], queryFn: () => api.decision(item.claim_id) });
  const evidence = useQuery({ queryKey: ["evidence", item.claim_id], queryFn: () => api.evidence(item.claim_id) });
  const ids = new Set(evidence.data?.evidences?.map((e) => e.evidence_id) ?? []);
  const d = decision.data;
  return (
    <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
      <div className="min-w-0 space-y-6 lg:col-span-7">
        <Card
          title="Motifs de la mise en revue"
          icon={ClipboardList}
          aside={<Link className="text-evidence underline" href={`/claims/${encodeURIComponent(item.claim_id)}`}>Ouvrir le dossier</Link>}
        >
          <ul className="list-disc space-y-1 pl-5 text-sm text-ink">
            {item.reasons.map((r) => (
              <li key={r}>
                <FrText text={r} />
              </li>
            ))}
          </ul>
          {item.fraud_signals && item.fraud_signals.length > 0 && (
            <div className="mt-4">
              <p className="mb-2 text-sm text-ink-faint">Signaux de risque expliqués (un signal n&apos;est pas une preuve de fraude)</p>
              <ul className="space-y-2">
                {item.fraud_signals.map((s) => (
                  <li key={s.signal_id} className="rounded-[12px] border border-line px-3 py-2 text-sm">
                    <div className="flex items-center gap-2">
                      <Tone tone={s.risk_level === "high" ? "excluded" : s.risk_level === "medium" ? "alert" : "neutral"}>{s.code}</Tone>
                      <span className="text-xs text-ink-faint">contribution {Math.round(s.contribution * 100)} %</span>
                    </div>
                    <p className="mt-1 text-ink-soft">
                      <FrText text={s.explanation} />
                    </p>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>
        <Card title="Recommandation des agents" icon={Bot} aside="décision proposée par la chaîne">
          {decision.isPending && <Loading />}
          {decision.isError && <ApiNotice error={decision.error} what="la décision proposée" />}
          {d && (
            <>
              <div className="mb-4 grid grid-cols-3 gap-2">
                <Stat label="Avis" value={<span className="text-[1rem]">{DECISION[d.decision].label}</span>} tone={DECISION[d.decision].tone} />
                <Stat label="Confiance" value={pct(d.confidence)} tone="axa" />
                <Stat label="Risque" value={d.fraud_score == null ? "—" : pct(d.fraud_score)} tone={d.fraud_score != null && d.fraud_score >= 0.7 ? "excluded" : "ink"} hint="indicateur" />
              </div>
              <DecisionView decision={d} evidenceIds={ids} />
            </>
          )}
        </Card>
        <Card title="Preuves du dossier" icon={Fingerprint}>
          {evidence.isPending && <Loading />}
          {evidence.isError && <ApiNotice error={evidence.error} what="les preuves" />}
          {evidence.data && <EvidenceList store={evidence.data} />}
        </Card>
      </div>
      <div className="min-w-0 space-y-6 lg:sticky lg:top-6 lg:col-span-5">
        <Card title="Votre décision" icon={Gavel}>
          <ReviewForm key={item.claim_id} item={item} decision={decision.data} />
        </Card>
        {history}
      </div>
    </div>
  );
}

export default function ReviewPage() {
  const queue = useQuery({ queryKey: ["reviews"], queryFn: api.pendingReviews, refetchInterval: 15_000 });
  const history = useQuery({ queryKey: ["review-history"], queryFn: api.reviewHistory });
  const items = [...(queue.data ?? [])].sort((a, b) => priority(b) - priority(a));
  const [selected, setSelected] = useState<string | null>(null);
  const current = items.find((i) => i.claim_id === selected) ?? items[0];
  const fraudCount = items.filter((i) => i.route === "fraud_review").length;

  const historyCard = (
    <Card title="Historique des interventions" icon={History} aside={history.data ? String(history.data.length) : undefined}>
      {history.isPending && <Loading />}
      {history.isError && <ApiNotice error={history.error} what="l'historique" />}
      {history.data && history.data.length === 0 && <p className="text-sm text-ink-soft">Aucune intervention enregistrée.</p>}
      {history.data && history.data.length > 0 && (
        <ol className="max-h-[26rem] space-y-3 overflow-y-auto pr-1 text-sm">
          {history.data.map((r) => (
            <li key={r.review_id} className="border-l-2 border-axa/20 pl-3">
              <p className="text-ink">
                <span className="font-mono">{r.claim_id}</span> — {ACTION_LABEL[r.action]}
              </p>
              <p className="text-xs text-ink-faint">
                {r.reviewer_id}
                {r.created_at && ` · ${fmt.format(new Date(r.created_at))}`}
              </p>
              <p className="text-xs text-ink-soft">{r.reason}</p>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );

  return (
    <>
      <PageHeader
        eyebrow="Espace revue humaine · arbitrage"
        title="Revue humaine"
        intro="Dossiers que la chaîne a choisi de ne pas trancher seule. Les revues fraude passent en premier, puis les signaux de risque les plus forts."
        metrics={
          queue.data
            ? [
                { label: "En attente", value: items.length },
                { label: "Revues fraude", value: fraudCount, hint: "jamais une accusation" },
                { label: "Revues humaines", value: items.length - fraudCount },
                { label: "Interventions", value: history.data?.length ?? "—" },
              ]
            : undefined
        }
      />
      <Card title="File d'attente" icon={Inbox} aside={queue.data ? String(items.length) : undefined} className="mb-6">
        {queue.isPending && <Loading />}
        {queue.isError && <ApiNotice error={queue.error} what="la file de revue" />}
        {queue.data && items.length === 0 && <Empty title="File vide">Aucun dossier n&apos;attend de revue.</Empty>}
        {items.length > 0 && (
          <ul className="flex gap-3 overflow-x-auto pb-1">
            {items.map((i) => {
              const on = current?.claim_id === i.claim_id;
              return (
                <li key={i.claim_id} className="shrink-0">
                  <button
                    onClick={() => setSelected(i.claim_id)}
                    aria-current={on}
                    className={clsx(
                      "lift w-56 rounded-[14px] border px-4 py-3 text-left transition-colors",
                      on ? "border-axa bg-axa text-white shadow-md" : "border-line bg-panel hover:border-axa/40",
                    )}
                  >
                    <span className={clsx("block font-mono text-sm font-medium", on ? "text-white" : "text-axa")}>{i.claim_id}</span>
                    <span className={clsx("mt-1 flex items-center gap-2 text-xs", on ? "text-white/80" : "text-ink-soft")}>
                      <span aria-hidden className={clsx("size-1.5 rounded-full", i.route === "fraud_review" ? "bg-axa-red" : "bg-alert")} />
                      {ROUTE[i.route as keyof typeof ROUTE] ?? i.route} · {fmt.format(new Date(i.queued_at))}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </Card>
      {current ? <ReviewDetail item={current} history={historyCard} /> : !queue.isPending && historyCard}
    </>
  );
}
