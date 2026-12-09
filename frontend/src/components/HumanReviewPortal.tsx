"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle, RefreshCw, UserCheck } from "lucide-react";
import React, { useState } from "react";

import {
  StatusBadge,
  toneForRisk,
  toneForRoute,
} from "@/components/StatusBadge";
import { fetchReviewQueue, submitHumanReview } from "@/lib/api";

export function HumanReviewPortal() {
  const queryClient = useQueryClient();
  const [onlyEscalated, setOnlyEscalated] = useState(true);
  const [actions, setActions] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});

  const queueQuery = useQuery({
    queryKey: ["review-queue", onlyEscalated],
    queryFn: () => fetchReviewQueue(onlyEscalated),
  });

  const reviewMutation = useMutation({
    mutationFn: ({
      claimId,
      decision,
      note,
    }: {
      claimId: string;
      decision: string;
      note: string;
    }) => submitHumanReview(claimId, decision, note),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["review-queue"] });
    },
  });

  const records = queueQuery.data ?? [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center gap-2.5">
          <UserCheck className="h-5 w-5 text-blue-600" />
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Portail Agent — File de Revue Humaine & Fraude
            </h2>
            <p className="text-xs text-slate-500">
              Persistance SQLite locale pour les dossiers necessitant une
              validation humaine.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-1.5 text-xs font-medium text-slate-700">
            <input
              type="checkbox"
              checked={onlyEscalated}
              onChange={(e) => setOnlyEscalated(e.target.checked)}
              className="rounded border-slate-300 text-blue-600"
            />
            Escalades uniquement
          </label>
          <button
            type="button"
            onClick={() => queueQuery.refetch()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Actualiser
          </button>
        </div>
      </div>

      {queueQuery.isLoading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
          Chargement de la file de revue...
        </div>
      ) : records.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
          Aucun dossier en attente. Executez CLM-SYN-002 ou CLM-SYN-003 depuis
          l&apos;onglet Soumission.
        </div>
      ) : (
        <div className="space-y-4">
          {records.map((rec) => {
            const selectedAction =
              actions[rec.claim_id] ?? "request_missing_docs";
            const noteVal = notes[rec.claim_id] ?? "";
            const d = rec.payload?.decision;

            return (
              <div
                key={rec.claim_id}
                className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-sm font-bold text-slate-900">
                      {rec.claim_id}
                    </span>
                    <StatusBadge
                      label={rec.route}
                      tone={toneForRoute(rec.route)}
                    />
                    <StatusBadge
                      label={`Fraude ${(rec.fraud_score * 100).toFixed(0)}% (${rec.fraud_risk})`}
                      tone={toneForRisk(rec.fraud_risk)}
                    />
                    <StatusBadge
                      label={`Statut: ${rec.status}`}
                      tone={rec.status === "reviewed" ? "emerald" : "slate"}
                    />
                  </div>
                  {rec.reviewer_decision && (
                    <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-700">
                      <CheckCircle className="h-4 w-4" />
                      Valide : {rec.reviewer_decision}
                    </span>
                  )}
                </div>

                {d && (
                  <div className="mt-3 space-y-2">
                    <p className="text-xs text-slate-700">{d.explanation}</p>
                    <ul className="space-y-0.5 text-xs text-slate-500">
                      {d.fraud_signals.map((sig, idx) => (
                        <li key={idx}>• {sig}</li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-12">
                  <select
                    aria-label={`Decision pour ${rec.claim_id}`}
                    value={selectedAction}
                    onChange={(e) =>
                      setActions((prev) => ({
                        ...prev,
                        [rec.claim_id]: e.target.value,
                      }))
                    }
                    className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs sm:col-span-4"
                  >
                    <option value="request_missing_docs">
                      Demander pieces manquantes
                    </option>
                    <option value="approve_covered">
                      Approuver indemnisation
                    </option>
                    <option value="confirm_decline">Confirmer refus</option>
                    <option value="escalate_siu_fraud">
                      Escalader enquete fraude (SIU)
                    </option>
                  </select>
                  <input
                    type="text"
                    placeholder="Notes d'audit gestionnaire..."
                    value={noteVal}
                    onChange={(e) =>
                      setNotes((prev) => ({
                        ...prev,
                        [rec.claim_id]: e.target.value,
                      }))
                    }
                    className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs sm:col-span-5"
                  />
                  <button
                    type="button"
                    disabled={reviewMutation.isPending}
                    onClick={() =>
                      reviewMutation.mutate({
                        claimId: rec.claim_id,
                        decision: selectedAction,
                        note: noteVal,
                      })
                    }
                    className="rounded-lg bg-slate-900 px-4 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60 sm:col-span-3"
                  >
                    Enregistrer la revue
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
