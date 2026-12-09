"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, Camera, Download, Info, Play } from "lucide-react";
import React, { useState } from "react";

import { StatusBadge } from "@/components/StatusBadge";
import {
  fetchLatestEvalReport,
  getEvalPdfUrl,
  runEvaluationSuite,
  runVehideEvaluation,
} from "@/lib/api";
import type { EvalReport, VehideEvalReport } from "@/lib/types";

export function EvalDashboard() {
  const queryClient = useQueryClient();
  const [vehide, setVehide] = useState<VehideEvalReport | null>(null);

  const latestQuery = useQuery({
    queryKey: ["eval-latest"],
    queryFn: fetchLatestEvalReport,
  });

  const evalMutation = useMutation({
    mutationFn: () => runEvaluationSuite(true),
    onSuccess: (data) => {
      queryClient.setQueryData(["eval-latest"], data);
    },
  });

  const vehideMutation = useMutation({
    mutationFn: () => runVehideEvaluation(30),
    onSuccess: (data) => setVehide(data),
  });

  const report: EvalReport | null | undefined = evalMutation.data ?? latestQuery.data;
  const s = report?.summary;
  const cm = report?.fraud_confusion_matrix;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex items-center gap-3">
          <BarChart3 className="h-5 w-5 text-blue-600" />
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Banc d&apos;Evaluation v2.0 & Metriques LLMOps (
              {s?.total_cases ?? 27} Cas + RAG 25 Clauses + VehiDE)
            </h2>
            <p className="text-xs text-slate-500">
              Synthetic, held-out, OCR image-PDF, cas limites (FP/FN),
              extraction champ par champ & benchmark RAG@4.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={evalMutation.isPending}
            onClick={() => evalMutation.mutate()}
            className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white shadow-sm hover:bg-blue-700 disabled:opacity-60"
          >
            <Play className="h-3.5 w-3.5" />
            {evalMutation.isPending
              ? "Evaluation en cours..."
              : "Lancer le benchmark complet"}
          </button>
          <button
            type="button"
            disabled={vehideMutation.isPending}
            onClick={() => vehideMutation.mutate()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            <Camera className="h-3.5 w-3.5" />
            {vehideMutation.isPending ? "VehiDE..." : "Tester VehiDE"}
          </button>
          <a
            href={getEvalPdfUrl()}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
          >
            <Download className="h-3.5 w-3.5" />
            Rapport PDF
          </a>
        </div>
      </div>

      {vehide && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xs font-semibold text-slate-900">
              Benchmark Photos Reelles VehiDE ({vehide.status})
            </h3>
            {vehide.status === "completed" ? (
              <div className="flex flex-wrap gap-3 font-mono text-xs text-slate-700">
                <span>Images: {vehide.images_evaluated}</span>
                <span>
                  Qualite:{" "}
                  {((vehide.quality_pass_rate || 0) * 100).toFixed(1)}%
                </span>
                <span>
                  Recall:{" "}
                  {((vehide.damage_detection_recall || 0) * 100).toFixed(1)}%
                </span>
                <span>
                  Zone Match: {((vehide.zone_match_rate || 0) * 100).toFixed(1)}
                  %
                </span>
              </div>
            ) : (
              <span className="text-xs text-amber-700">{vehide.message}</span>
            )}
          </div>
        </div>
      )}

      {latestQuery.isLoading && !report && (
        <div className="rounded-xl border border-slate-200 bg-white p-6 text-center text-xs text-slate-500 shadow-sm">
          Chargement du dernier rapport d&apos;evaluation...
        </div>
      )}

      {report && s && cm && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-[11px] text-slate-500">Decision Acc.</div>
              <div className="mt-1 text-xl font-bold text-emerald-700">
                {(s.decision_accuracy * 100).toFixed(1)}%
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-[11px] text-slate-500">Core Route Acc.</div>
              <div className="mt-1 text-xl font-bold text-blue-700">
                {((s.core_route_accuracy ?? s.route_accuracy) * 100).toFixed(1)}%
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-[11px] text-slate-500">
                Citations Invalides
              </div>
              <div className="mt-1 text-xl font-bold text-emerald-700">
                {(s.invalid_citation_rate * 100).toFixed(1)}%
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-[11px] text-slate-500">
                Fraud F1 (thr 0.55)
              </div>
              <div className="mt-1 text-xl font-bold text-slate-900">
                {s.fraud_f1.toFixed(3)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-[11px] text-slate-500">
                Extraction Exacte
              </div>
              <div className="mt-1 text-xl font-bold text-emerald-700">
                {((s.mean_field_exact_accuracy ?? 1) * 100).toFixed(1)}%
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-[11px] text-slate-500">RAG@4 (25 cl.)</div>
              <div className="mt-1 text-xl font-bold text-slate-900">
                {((s.rag_25_clauses_recall_at_4 ?? 1) * 100).toFixed(0)}% /{" "}
                {s.p95_latency_ms.toFixed(0)}ms
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            {/* Confusion matrix & Known Limits */}
            <div className="space-y-6 lg:col-span-4">
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h3 className="mb-3 text-sm font-semibold text-slate-900">
                  Matrice de Confusion Fraude (High vs Non-High)
                </h3>
                <div className="grid grid-cols-2 gap-2 text-center">
                  <div className="rounded-lg bg-emerald-50 p-4">
                    <div className="text-xs font-medium text-emerald-800">
                      True Positive
                    </div>
                    <div className="mt-1 text-2xl font-bold text-emerald-900">
                      {cm.tp}
                    </div>
                  </div>
                  <div className="rounded-lg bg-rose-50 p-4">
                    <div className="text-xs font-medium text-rose-800">
                      False Positive
                    </div>
                    <div className="mt-1 text-2xl font-bold text-rose-900">
                      {cm.fp}
                    </div>
                  </div>
                  <div className="rounded-lg bg-amber-50 p-4">
                    <div className="text-xs font-medium text-amber-800">
                      False Negative
                    </div>
                    <div className="mt-1 text-2xl font-bold text-amber-900">
                      {cm.fn}
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-100 p-4">
                    <div className="text-xs font-medium text-slate-700">
                      True Negative
                    </div>
                    <div className="mt-1 text-2xl font-bold text-slate-900">
                      {cm.tn}
                    </div>
                  </div>
                </div>
                <p className="mt-3 text-xs text-slate-500">
                  Mode: <span className="font-semibold">{report.mode}</span> |{" "}
                  {s.total_cases} cas ({s.synthetic_dev_cases} synthetic +{" "}
                  {s.held_out_and_perturbation_cases} held-out/OCR/borderline)
                </p>
              </div>

              {report.threshold_sensitivity &&
                report.threshold_sensitivity.length > 0 && (
                  <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                    <h3 className="mb-3 text-sm font-semibold text-slate-900">
                      Sensibilite au Seuil Fraude (0.40 / 0.55 / 0.70)
                    </h3>
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-slate-200 text-slate-500">
                        <tr>
                          <th className="py-1.5 pr-2">Seuil</th>
                          <th className="py-1.5 pr-2">P / R</th>
                          <th className="py-1.5 pr-2">F1</th>
                          <th className="py-1.5">FP / FN</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 font-mono text-[11px]">
                        {report.threshold_sensitivity.map((t) => (
                          <tr
                            key={t.threshold}
                            className={
                              t.threshold === 0.55 ? "bg-blue-50/60" : ""
                            }
                          >
                            <td className="py-1.5 pr-2 font-semibold text-slate-800">
                              {t.threshold.toFixed(2)}
                            </td>
                            <td className="py-1.5 pr-2">
                              {t.precision.toFixed(2)} / {t.recall.toFixed(2)}
                            </td>
                            <td className="py-1.5 pr-2 font-semibold">
                              {t.f1.toFixed(3)}
                            </td>
                            <td className="py-1.5">
                              {t.fp} / {t.fn}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

              {report.field_extraction_metrics && (
                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                  <h3 className="mb-3 text-sm font-semibold text-slate-900">
                    Extraction par Champ & RAG 25 Clauses
                  </h3>
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 text-slate-500">
                      <tr>
                        <th className="py-1.5 pr-2">Champ</th>
                        <th className="py-1.5 pr-2">Exact Acc</th>
                        <th className="py-1.5">P / R</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 font-mono text-[11px]">
                      {Object.entries(report.field_extraction_metrics).map(
                        ([fname, m]) => (
                          <tr key={fname}>
                            <td className="py-1.5 pr-2 font-semibold text-slate-800">
                              {fname}
                            </td>
                            <td className="py-1.5 pr-2 text-emerald-700">
                              {(m.exact_match_accuracy * 100).toFixed(1)}%
                            </td>
                            <td className="py-1.5">
                              {m.precision.toFixed(2)} / {m.recall.toFixed(2)}
                            </td>
                          </tr>
                        ),
                      )}
                    </tbody>
                  </table>
                  {report.rag_benchmark && (
                    <div className="mt-3 rounded-lg bg-slate-50 p-2.5 font-mono text-[11px] text-slate-700">
                      RAG {report.rag_benchmark.total_clauses} clauses (top_k=
                      {report.rag_benchmark.top_k}): Recall@4=
                      {report.rag_benchmark.recall_at_4.toFixed(2)} |
                      Precision@4=
                      {report.rag_benchmark.precision_at_4.toFixed(2)} | MRR=
                      {report.rag_benchmark.mrr.toFixed(2)}
                    </div>
                  )}
                </div>
              )}

              {report.known_limits && report.known_limits.length > 0 && (
                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                  <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                    <Info className="h-4 w-4 text-blue-600" />
                    Limites Connues Documentees
                  </h3>
                  <ul className="space-y-1.5 text-xs text-slate-600">
                    {report.known_limits.map((lim, idx) => (
                      <li key={idx}>• {lim}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            {/* Case breakdown & Stage breakdown */}
            <div className="space-y-6 lg:col-span-8">
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h3 className="mb-3 text-sm font-semibold text-slate-900">
                  Resultats Detailles par Cas ({report.cases.length})
                </h3>
                <div className="panel-scroll max-h-[300px] overflow-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="sticky top-0 border-b border-slate-200 bg-white text-slate-500">
                      <tr>
                        <th className="py-2 pr-2">Suite</th>
                        <th className="py-2 pr-2">Claim ID</th>
                        <th className="py-2 pr-2">Decision</th>
                        <th className="py-2 pr-2">Route</th>
                        <th className="py-2 pr-2">Fraude</th>
                        <th className="py-2 pr-2">Citations</th>
                        <th className="py-2 text-right">Latence</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {report.cases.map((c) => (
                        <tr key={c.claim_id}>
                          <td className="py-2 pr-2 font-mono text-[11px] text-slate-500">
                            {c.suite}
                          </td>
                          <td className="py-2 pr-2 font-mono font-semibold text-slate-900">
                            {c.claim_id}
                          </td>
                          <td className="py-2 pr-2">
                            <StatusBadge
                              label={c.actual_decision}
                              tone={c.decision_ok ? "emerald" : "rose"}
                            />
                          </td>
                          <td className="py-2 pr-2">
                            <StatusBadge
                              label={c.actual_route}
                              tone={c.route_ok ? "blue" : "rose"}
                            />
                          </td>
                          <td className="py-2 pr-2 font-mono text-[11px]">
                            {c.fraud_score.toFixed(2)} ({c.actual_fraud_risk})
                          </td>
                          <td className="py-2 pr-2">
                            <StatusBadge
                              label={c.citations_valid ? "100% OK" : "Invalid"}
                              tone={c.citations_valid ? "emerald" : "rose"}
                            />
                          </td>
                          <td className="py-2 text-right font-mono text-[11px] text-slate-500">
                            {c.latency_ms.toFixed(1)} ms
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {report.stage_breakdown && (
                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                  <h3 className="mb-3 text-sm font-semibold text-slate-900">
                    Metriques & Erreurs par Etape (Stage Breakdown)
                  </h3>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-slate-200 text-slate-500">
                        <tr>
                          <th className="py-1.5 pr-2">Etape</th>
                          <th className="py-1.5 pr-2">Runs</th>
                          <th className="py-1.5 pr-2">Erreurs</th>
                          <th className="py-1.5 pr-2">Mean ms</th>
                          <th className="py-1.5 pr-2">p95 ms</th>
                          <th className="py-1.5">LLM Calls</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {Object.entries(report.stage_breakdown).map(
                          ([name, st]) => (
                            <tr key={name}>
                              <td className="py-1.5 pr-2 font-mono text-[11px] font-semibold text-slate-800">
                                {name}
                              </td>
                              <td className="py-1.5 pr-2">{st.runs}</td>
                              <td className="py-1.5 pr-2">{st.errors}</td>
                              <td className="py-1.5 pr-2 font-mono">
                                {st.mean_latency_ms.toFixed(1)}
                              </td>
                              <td className="py-1.5 pr-2 font-mono">
                                {st.p95_latency_ms.toFixed(1)}
                              </td>
                              <td className="py-1.5 font-mono">
                                {st.llm_calls}
                              </td>
                            </tr>
                          ),
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
