"use client";

import { CheckCircle2, EyeOff, Lock, ShieldCheck, XCircle } from "lucide-react";
import React, { useState } from "react";

import type { PipelineResult } from "@/lib/types";

export function BlindArbitratorView({
  result,
}: {
  result: PipelineResult | null;
}) {
  const [selectedCitation, setSelectedCitation] = useState<string | null>(null);

  if (!result || !result.evidence_store) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-slate-500 shadow-sm">
        <EyeOff className="mx-auto mb-3 h-10 w-10 text-slate-300" />
        <p className="text-sm font-medium text-slate-700">
          Executez d&apos;abord un dossier dans l&apos;onglet Soumission
        </p>
        <p className="mt-1 text-xs">
          Cette vue demontre la frontiere stricte entre les pieces brutes et
          l&apos;EvidenceStore valide lu par l&apos;Arbitre Aveugle.
        </p>
      </div>
    );
  }

  const store = result.evidence_store;
  const val = result.citation_validation;
  const citedSet = new Set(result.decision.citations);

  return (
    <div className="space-y-6">
      {/* Blind Boundary Banner */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-emerald-200 bg-emerald-50/70 p-4">
        <div className="flex items-start gap-3">
          <div className="rounded-lg bg-emerald-600 p-2 text-white">
            <Lock className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-sm font-bold text-emerald-950">
              Frontiere Arbitre Aveugle Active ({result.claim_id})
            </h2>
            <p className="text-xs text-emerald-800">
              Les pieces brutes (images SVG/JPG, devis TXT/PDF, audio, JSON
              initial) sont isolees chez les specialistes. L&apos;Arbitre ne
              recoit strictement que cet EvidenceStore valide et les clauses
              RAG.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 rounded-lg border border-emerald-300 bg-white px-3 py-1.5 text-xs font-semibold">
          {val?.valid ? (
            <>
              <ShieldCheck className="h-4 w-4 text-emerald-600" />
              <span className="text-emerald-700">
                Validateur 3 niveaux : 100% conforme (retries:{" "}
                {result.schema_retries})
              </span>
            </>
          ) : (
            <>
              <XCircle className="h-4 w-4 text-rose-600" />
              <span className="text-rose-700">Citation invalide detectee</span>
            </>
          )}
        </div>
      </div>

      {/* Clickable citation filter bar */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="mb-2 text-xs font-semibold text-slate-700">
          Citations de la decision (cliquer pour surligner la preuve ou clause)
        </div>
        <div className="flex flex-wrap gap-2">
          {result.decision.citations.map((cid) => {
            const active = selectedCitation === cid;
            return (
              <button
                key={cid}
                type="button"
                onClick={() => setSelectedCitation(active ? null : cid)}
                className={`rounded-md border px-2.5 py-1 font-mono text-xs font-semibold transition ${
                  active
                    ? "border-blue-600 bg-blue-600 text-white"
                    : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
                }`}
              >
                {cid}
              </button>
            );
          })}
        </div>
      </div>

      {/* 2-Column Split: EvidenceStore vs Contract RAG + Telemetry */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-7">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">
              EvidenceStore Structure ({store.evidences.length} preuves)
            </h3>
            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
              consistency: {store.consistency.status}
            </span>
          </div>

          <div className="panel-scroll max-h-[460px] space-y-2.5 overflow-y-auto pr-1">
            {store.evidences.map((ev) => {
              const isSelected = selectedCitation === ev.evidence_id;
              const isCited = citedSet.has(ev.evidence_id);
              return (
                <div
                  key={ev.evidence_id}
                  className={`rounded-lg border p-3 transition ${
                    isSelected
                      ? "border-blue-500 bg-blue-50/70 ring-2 ring-blue-500/20"
                      : isCited
                        ? "border-emerald-200 bg-emerald-50/30"
                        : "border-slate-200 bg-white"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-xs font-bold text-slate-900">
                      {ev.evidence_id}
                    </span>
                    <div className="flex items-center gap-1.5 text-[11px]">
                      <span className="rounded bg-slate-100 px-2 py-0.5 font-medium text-slate-700">
                        {ev.source_type}
                      </span>
                      <span className="text-slate-500">
                        conf: {(ev.confidence * 100).toFixed(0)}%
                      </span>
                      {isCited && (
                        <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                      )}
                    </div>
                  </div>
                  <p className="mt-1.5 text-xs text-slate-700">{ev.claim}</p>
                  {ev.source_ref && (
                    <p className="mt-1 font-mono text-[11px] text-slate-400">
                      ref: {ev.source_ref}
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        <div className="space-y-6 lg:col-span-5">
          {/* RAG Clauses */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h3 className="mb-3 text-sm font-semibold text-slate-900">
              Clauses Contractuelles (Hybrid BM25 + RRF)
            </h3>
            <div className="space-y-2.5">
              {result.retrieved_clauses.map((c) => {
                const isSelected = selectedCitation === c.clause_id;
                const isCited = citedSet.has(c.clause_id);
                return (
                  <div
                    key={c.clause_id}
                    className={`rounded-lg border p-3 ${
                      isSelected
                        ? "border-blue-500 bg-blue-50/70"
                        : isCited
                          ? "border-indigo-200 bg-indigo-50/40"
                          : "border-slate-200"
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs font-semibold">
                      <span className="font-mono text-indigo-800">
                        {c.clause_id} — {c.title}
                      </span>
                      <span className="text-[11px] text-slate-400">
                        RRF {c.score.toFixed(4)}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-600">{c.text}</p>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Stage Telemetry */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h3 className="mb-3 text-sm font-semibold text-slate-900">
              Trace d&apos;execution par etape
            </h3>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500">
                  <tr>
                    <th className="py-1.5 pr-2">Etape</th>
                    <th className="py-1.5 pr-2">Modele / Route</th>
                    <th className="py-1.5 pr-2">Statut</th>
                    <th className="py-1.5 text-right">Latence</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {result.stage_telemetry.map((st, idx) => (
                    <tr key={idx}>
                      <td className="py-1.5 pr-2 font-mono text-[11px] text-slate-800">
                        {st.stage}
                      </td>
                      <td className="py-1.5 pr-2 font-mono text-[10px] text-slate-500">
                        {st.routed_via || (st.used_llm ? "llm" : "deterministe")}
                      </td>
                      <td className="py-1.5 pr-2 text-[11px] text-slate-600">
                        {st.status}
                      </td>
                      <td className="py-1.5 text-right font-mono text-[11px] text-slate-600">
                        {st.latency_ms.toFixed(1)} ms
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
