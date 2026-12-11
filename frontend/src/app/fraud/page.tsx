"use client";

import { useQueries, useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ShieldAlert } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo } from "react";
import { ApiNotice, Empty, EvidenceChip, Loading, PageHeader, Panel, StateBadge, Tone } from "@/components/ui";
import { api, type FraudAssessmentResponse } from "@/lib/api/client";
import { SIGNAL_LABEL } from "@/lib/evidence-graph";
import { FrText } from "@/components/fr-text";

const FOLLOWED = 20;
const RISK: Record<string, { label: string; tone: "excluded" | "alert" | "covered" | "neutral" }> = {
  high: { label: "élevé", tone: "excluded" },
  medium: { label: "moyen", tone: "alert" },
  low: { label: "faible", tone: "covered" },
  unknown: { label: "non évaluable", tone: "neutral" },
};
const risk = (level: string) => RISK[level] ?? { label: level, tone: "neutral" as const };
const TONE_TEXT = { excluded: "text-excluded", alert: "text-alert", covered: "text-covered", neutral: "text-ink-soft" } as const;
const pct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 100)} %`);

function ScoreBar({ score, level }: { score: number | null | undefined; level: string }) {
  const tone = risk(level).tone;
  return (
    <div className="flex items-center gap-2">
      <div
        className="h-1.5 w-16 shrink-0 overflow-hidden rounded-full bg-line"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={score == null ? undefined : Math.round(score * 100)}
        aria-label="Indicateur de risque"
      >
        {score != null && (
          <div
            className={clsx(
              "h-full rounded-full",
              tone === "excluded" && "bg-excluded",
              tone === "alert" && "bg-alert",
              tone === "covered" && "bg-covered",
              tone === "neutral" && "bg-ink-faint",
            )}
            style={{ width: `${Math.round(score * 100)}%` }}
          />
        )}
      </div>
      <span className="whitespace-nowrap tabular-nums text-ink">{pct(score)}</span>
    </div>
  );
}

function Detail({ a }: { a: FraudAssessmentResponse }) {
  const signals = [...(a.signals ?? [])].sort((x, y) => y.contribution - x.contribution);
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <Tone tone={risk(a.risk_level).tone}>risque {risk(a.risk_level).label}</Tone>
        <ScoreBar score={a.score} level={a.risk_level} />
        <span className="text-sm text-ink-soft">
          {signals.length} {signals.length > 1 ? "signaux" : "signal"}
        </span>
      </div>
      {a.reason && (
        <p className="text-sm text-ink-soft">
          Motif : <span className="text-ink"><FrText text={a.reason} /></span>
        </p>
      )}
      {signals.length === 0 ? (
        <p className="text-sm text-ink-soft">Aucun signal de risque n&apos;a été relevé sur ce dossier.</p>
      ) : (
        <ol className="space-y-3">
          {signals.map((s) => (
            <li key={s.signal_id} className="rounded-md border border-line px-4 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-ink">{SIGNAL_LABEL[s.code] ?? s.code}</span>
                <Tone tone={risk(s.risk_level).tone}>{risk(s.risk_level).label}</Tone>
                <span className="text-xs text-ink-faint">contribution {pct(s.contribution)}</span>
                <span className="text-xs text-ink-faint">{s.is_deterministic ? "règle déterministe" : "estimation probabiliste"}</span>
              </div>
              <p className="mt-1 text-sm text-ink-soft">
                <FrText text={s.explanation} />
                <span className="ml-1 font-mono text-xs text-ink-faint">({s.code})</span>
              </p>
              {(s.evidence_ids?.length ?? 0) > 0 && (
                <div className="mt-2 flex flex-wrap items-center gap-1.5">
                  <span className="text-xs text-ink-faint">Preuves :</span>
                  {(s.evidence_ids ?? []).map((id) => (
                    <EvidenceChip key={id} id={id} href={`/claims/${encodeURIComponent(a.claim_id)}#${id}`} />
                  ))}
                </div>
              )}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

function RiskRoom() {
  const router = useRouter();
  const params = useSearchParams();
  const claims = useQuery({ queryKey: ["claims"], queryFn: api.listClaims, refetchInterval: 15_000 });
  const followed = useMemo(
    () => [...(claims.data ?? [])].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, FOLLOWED),
    [claims.data],
  );
  const assessments = useQueries({
    queries: followed.map((c) => ({
      queryKey: ["fraud-assessment", c.claim_id],
      queryFn: () => api.fraudAssessment(c.claim_id),
      retry: false,
    })),
  });

  if (claims.isError) return <ApiNotice error={claims.error} what="les signaux de risque" />;
  if (claims.isPending) return <Loading label="Lecture des dossiers" />;
  if (!followed.length) return <Empty title="Aucun dossier enregistré" />;

  const rows = followed
    .map((c, i) => ({ claim: c, q: assessments[i] }))
    .sort((x, y) => (y.q.data?.score ?? -1) - (x.q.data?.score ?? -1));
  const ready = rows.filter((r) => r.q.data).map((r) => r.q.data!);
  const counts = ready.reduce<Record<string, number>>((acc, a) => ({ ...acc, [a.risk_level]: (acc[a.risk_level] ?? 0) + 1 }), {});
  const selectedId = params.get("claim") ?? rows.find((r) => r.q.data)?.claim.claim_id ?? null;
  const selected = rows.find((r) => r.claim.claim_id === selectedId);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-3" aria-label="Répartition par niveau de risque">
        {(["high", "medium", "low"] as const).map((lvl) => (
          <div key={lvl} className="glass min-w-[9rem] flex-1 rounded-[16px] px-4 py-3">
            <p className="text-[0.8rem] text-ink-faint">Risque {risk(lvl).label}</p>
            <p className={clsx("text-2xl font-semibold tabular-nums", TONE_TEXT[risk(lvl).tone])}>{counts[lvl] ?? 0}</p>
          </div>
        ))}
        <div className="glass min-w-[9rem] flex-1 rounded-[16px] px-4 py-3">
          <p className="text-[0.8rem] text-ink-faint">Non évaluable</p>
          <p className="text-2xl font-semibold tabular-nums text-ink-soft">
            {rows.length - ready.filter((a) => ["high", "medium", "low"].includes(a.risk_level)).length}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <Panel title="Dossiers par indicateur de risque" aside={`${rows.length} dossiers`}>
          <div className="relative overflow-x-auto">
            <table className="w-full min-w-[22rem] text-sm">
              <caption className="sr-only">Indicateur de risque par dossier</caption>
              <thead>
                <tr className="border-b border-line text-left text-ink-faint">
                  <th className="pb-2 font-normal">Dossier</th>
                  <th className="pb-2 font-normal">Indicateur</th>
                  <th className="pb-2 font-normal">Signaux</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(({ claim, q }) => (
                  <tr
                    key={claim.claim_id}
                    className={clsx("border-b border-line last:border-0", claim.claim_id === selectedId && "bg-evidence-tint")}
                  >
                    <td className="py-2.5 pr-3">
                      <button
                        type="button"
                        className="font-mono text-ink hover:text-evidence"
                        aria-current={claim.claim_id === selectedId}
                        onClick={() => router.replace(`/fraud?claim=${encodeURIComponent(claim.claim_id)}`, { scroll: false })}
                      >
                        {claim.claim_id}
                      </button>
                      <span className="mt-1 block">
                        <StateBadge state={claim.state} />
                      </span>
                    </td>
                    <td className="py-2.5 pr-3">
                      {q.isPending && <span className="text-xs text-ink-faint">…</span>}
                      {q.isError && <span className="text-xs text-ink-faint">non évalué</span>}
                      {q.data && q.data.score == null && <span className="text-xs text-ink-faint">non évaluable</span>}
                      {q.data && q.data.score != null && <ScoreBar score={q.data.score} level={q.data.risk_level} />}
                    </td>
                    <td className="py-2.5 tabular-nums text-ink-soft">{q.data ? q.data.signals?.length ?? 0 : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>

        <Panel
          title={selected ? `Signaux de ${selected.claim.claim_id}` : "Signaux"}
          aside={
            selected ? (
              <span className="flex flex-wrap gap-3">
                <Link className="text-evidence underline-offset-2 hover:underline" href={`/claims/${encodeURIComponent(selected.claim.claim_id)}/decision`}>
                  Décision
                </Link>
                <Link className="text-evidence underline-offset-2 hover:underline" href={`/claims/${encodeURIComponent(selected.claim.claim_id)}#graphe`}>
                  Graphe des preuves
                </Link>
              </span>
            ) : undefined
          }
        >
          {!selected && <p className="text-sm text-ink-soft">Sélectionnez un dossier.</p>}
          {selected?.q.isPending && <Loading />}
          {selected?.q.isError && <ApiNotice error={selected.q.error} what="l'évaluation du risque de ce dossier" />}
          {selected?.q.data && <Detail a={selected.q.data} />}
        </Panel>
      </div>
    </div>
  );
}

export default function FraudPage() {
  return (
    <>
      <PageHeader
        title="Signaux de risque"
        intro="Indicateurs calculés à partir des preuves des dossiers, pour orienter la revue humaine. Un indicateur élevé n'est jamais une fraude établie : il demande seulement qu'un gestionnaire regarde le dossier."
      />
      <div className="mb-6 flex items-start gap-3 rounded-md border border-alert/30 bg-alert-tint px-4 py-3 text-sm text-ink-soft" role="note">
        <ShieldAlert className="mt-0.5 size-4 shrink-0 text-alert" aria-hidden />
        <p>
          Aucune accusation automatique : chaque signal cite les preuves qui le déclenchent, et la décision finale d&apos;un
          dossier signalé revient à un gestionnaire.
        </p>
      </div>
      <Suspense fallback={<Loading label="Ouverture des signaux de risque" />}>
        <RiskRoom />
      </Suspense>
    </>
  );
}
