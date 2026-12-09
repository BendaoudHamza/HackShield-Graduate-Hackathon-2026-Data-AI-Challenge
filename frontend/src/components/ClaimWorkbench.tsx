"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  FileAudio,
  FileText,
  Image as ImageIcon,
  Play,
  ShieldAlert,
  Upload,
} from "lucide-react";
import React, { useEffect, useState } from "react";

import {
  StatusBadge,
  toneForDecision,
  toneForRisk,
  toneForRoute,
} from "@/components/StatusBadge";
import {
  fetchFixtureAttachments,
  getApiBaseUrl,
  runFixtureClaim,
  uploadClaimBundle,
} from "@/lib/api";
import type { PipelineResult } from "@/lib/types";

const FIXTURES = [
  {
    id: "CLM-DEMO-001",
    label: "CLM-DEMO-001 — Demo Complete (3 SVGs + Devis)",
  },
  {
    id: "CLM-SYN-001",
    label: "CLM-SYN-001 — Collision Couverte (Auto)",
  },
  {
    id: "CLM-SYN-002",
    label: "CLM-SYN-002 — Devis Manquant (Revue Humaine C-03)",
  },
  {
    id: "CLM-SYN-003",
    label: "CLM-SYN-003 — Contradictions (Revue Fraude C-04)",
  },
  {
    id: "CLM-SYN-004",
    label: "CLM-SYN-004 — Panne Mecanique Exclue (C-02)",
  },
];

const PERTURBATIONS = [
  { id: "none", label: "Aucune (Cas original)" },
  { id: "drop_estimate", label: "Supprimer le devis (Piece manquante)" },
  { id: "shift_date", label: "Decaler la date hors police (2024-01-01)" },
  { id: "corrupt_image", label: "Injecter une image corrompue (low_quality)" },
  {
    id: "prompt_injection",
    label: "Injecter un prompt malveillant dans le devis",
  },
];

function inferAttachmentType(fileName: string): string {
  const low = fileName.toLowerCase();
  if (
    low.endsWith(".wav") ||
    low.endsWith(".mp3") ||
    low.endsWith(".m4a") ||
    low.endsWith(".ogg") ||
    low.endsWith(".flac") ||
    low.includes("audio") ||
    low.includes("transcript")
  ) {
    return "audio";
  }
  if (
    low.endsWith(".svg") ||
    low.endsWith(".png") ||
    low.endsWith(".jpg") ||
    low.endsWith(".jpeg") ||
    low.endsWith(".webp")
  ) {
    return "image";
  }
  return "pdf";
}

interface ClaimWorkbenchProps {
  lastResult: PipelineResult | null;
  onResult: (res: PipelineResult) => void;
  onInspectBlind: () => void;
}

export function ClaimWorkbench({
  lastResult,
  onResult,
  onInspectBlind,
}: ClaimWorkbenchProps) {
  const queryClient = useQueryClient();
  const [mode, setMode] = useState<"fixture" | "upload">("fixture");
  const [fixtureId, setFixtureId] = useState("CLM-DEMO-001");
  const [perturbation, setPerturbation] = useState("none");

  // Custom upload state
  const [claimId, setClaimId] = useState("CLM-CUSTOM-001");
  const [incidentDate, setIncidentDate] = useState("2026-11-17");
  const [incidentType, setIncidentType] = useState("collision");
  const [description, setDescription] = useState(
    "Choc lateral gauche en stationnement.",
  );
  const [estimatedAmount, setEstimatedAmount] = useState("1850");
  const [deductible, setDeductible] = useState("300");
  const [files, setFiles] = useState<File[]>([]);
  const [imagePreviews, setImagePreviews] = useState<
    { name: string; url: string; sizeKb: number }[]
  >([]);

  useEffect(() => {
    const imgs = files
      .filter((f) => inferAttachmentType(f.name) === "image")
      .map((f) => ({
        name: f.name,
        url: URL.createObjectURL(f),
        sizeKb: Math.max(1, Math.round(f.size / 1024)),
      }));
    setImagePreviews(imgs);
    return () => {
      for (const p of imgs) {
        URL.revokeObjectURL(p.url);
      }
    };
  }, [files]);

  const attachmentsQuery = useQuery({
    queryKey: ["fixture-attachments", fixtureId],
    queryFn: () => fetchFixtureAttachments(fixtureId),
    enabled: mode === "fixture",
  });

  const fixtureMutation = useMutation({
    mutationFn: () => runFixtureClaim(fixtureId, perturbation),
    onSuccess: (res) => {
      onResult(res);
      queryClient.invalidateQueries({ queryKey: ["review-queue"] });
    },
  });

  const uploadMutation = useMutation({
    mutationFn: () => {
      const payload = {
        claim_id: claimId,
        domain: "auto",
        estimated_amount_eur: Number(estimatedAmount) || 0,
        incident: {
          date: incidentDate,
          type: incidentType,
          description,
        },
        policy: {
          policy_id: "POL-CUSTOM-001",
          product: "auto-premium",
          effective_from: "2026-01-01",
          effective_to: "2026-12-31",
          coverage: ["collision_damage", "glass"],
          deductible_eur: Number(deductible) || 0,
        },
        attachments: files.map((f) => ({
          type: inferAttachmentType(f.name),
          path: f.name,
        })),
      };
      return uploadClaimBundle(payload, files);
    },
    onSuccess: (res) => {
      onResult(res);
      queryClient.invalidateQueries({ queryKey: ["review-queue"] });
    },
  });

  const isRunning = fixtureMutation.isPending || uploadMutation.isPending;
  const activeError = fixtureMutation.error || uploadMutation.error;
  const d = lastResult?.decision;

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      {/* Left column: Submission controls */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-5">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-base font-semibold text-slate-900">
            Soumission du Dossier Sinistre
          </h2>
          <div
            role="group"
            aria-label="Mode de soumission"
            className="inline-flex rounded-lg border border-slate-200 bg-slate-100 p-0.5"
          >
            <button
              type="button"
              onClick={() => setMode("fixture")}
              className={`rounded-md px-3 py-1 text-xs font-medium transition ${
                mode === "fixture"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Referentiel & Perturbations
            </button>
            <button
              type="button"
              onClick={() => setMode("upload")}
              className={`rounded-md px-3 py-1 text-xs font-medium transition ${
                mode === "upload"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Upload 4 Modalites
            </button>
          </div>
        </div>

        {mode === "fixture" ? (
          <div className="space-y-4">
            <div>
              <label
                htmlFor="fixture-select"
                className="mb-1.5 block text-xs font-medium text-slate-700"
              >
                Dossier de test
              </label>
              <select
                id="fixture-select"
                value={fixtureId}
                onChange={(e) => setFixtureId(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
              >
                {FIXTURES.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.label}
                  </option>
                ))}
              </select>
            </div>

            {/* Live visual preview of fixture SVGs & documents */}
            {attachmentsQuery.data && attachmentsQuery.data.length > 0 && (
              <div>
                <div className="mb-1.5 text-xs font-medium text-slate-600">
                  Apercu des pieces jointes du dossier
                </div>
                <div className="grid grid-cols-2 gap-2">
                  {attachmentsQuery.data.map((att) =>
                    att.filename.toLowerCase().endsWith(".svg") ? (
                      <div
                        key={att.filename}
                        className="overflow-hidden rounded-lg border border-slate-200 bg-slate-50 p-1.5"
                      >
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={`${getApiBaseUrl()}${att.url}`}
                          alt={att.filename}
                          width={240}
                          height={140}
                          className="h-24 w-full rounded object-contain bg-white"
                        />
                        <div className="mt-1 truncate text-[10px] font-mono text-slate-600">
                          {att.filename}
                        </div>
                      </div>
                    ) : (
                      <div
                        key={att.filename}
                        className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 p-2 text-[11px] text-slate-700"
                      >
                        <FileText className="h-4 w-4 shrink-0 text-blue-600" />
                        <span className="truncate font-mono">
                          {att.filename}
                        </span>
                      </div>
                    ),
                  )}
                </div>
              </div>
            )}

            <div>
              <label
                htmlFor="perturbation-select"
                className="mb-1.5 block text-xs font-medium text-slate-700"
              >
                Test de perturbation live (Robustesse)
              </label>
              <select
                id="perturbation-select"
                value={perturbation}
                onChange={(e) => setPerturbation(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
              >
                {PERTURBATIONS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </select>
            </div>

            <button
              type="button"
              disabled={isRunning}
              onClick={() => fixtureMutation.mutate()}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-blue-700 disabled:opacity-60"
            >
              <Play className="h-4 w-4" />
              {isRunning
                ? "Execution du pipeline..."
                : "Executer le Pipeline Multimodal"}
            </button>
          </div>
        ) : (
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              uploadMutation.mutate();
            }}
          >
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label
                  htmlFor="claim-id-input"
                  className="mb-1 block text-xs font-medium text-slate-700"
                >
                  ID Sinistre
                </label>
                <input
                  id="claim-id-input"
                  value={claimId}
                  onChange={(e) => setClaimId(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                  required
                />
              </div>
              <div>
                <label
                  htmlFor="inc-date-input"
                  className="mb-1 block text-xs font-medium text-slate-700"
                >
                  Date incident
                </label>
                <input
                  id="inc-date-input"
                  value={incidentDate}
                  onChange={(e) => setIncidentDate(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                  required
                />
              </div>
            </div>

            <div className="grid grid-cols-3 gap-3">
              <div>
                <label
                  htmlFor="inc-type-select"
                  className="mb-1 block text-xs font-medium text-slate-700"
                >
                  Type
                </label>
                <select
                  id="inc-type-select"
                  value={incidentType}
                  onChange={(e) => setIncidentType(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm"
                >
                  <option value="collision">collision</option>
                  <option value="mechanical_failure">mechanical_failure</option>
                </select>
              </div>
              <div>
                <label
                  htmlFor="amount-input"
                  className="mb-1 block text-xs font-medium text-slate-700"
                >
                  Montant (EUR)
                </label>
                <input
                  id="amount-input"
                  type="number"
                  value={estimatedAmount}
                  onChange={(e) => setEstimatedAmount(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label
                  htmlFor="deductible-input"
                  className="mb-1 block text-xs font-medium text-slate-700"
                >
                  Franchise (EUR)
                </label>
                <input
                  id="deductible-input"
                  type="number"
                  value={deductible}
                  onChange={(e) => setDeductible(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="desc-input"
                className="mb-1 block text-xs font-medium text-slate-700"
              >
                Description
              </label>
              <textarea
                id="desc-input"
                rows={2}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>

            <div>
              <label
                htmlFor="file-upload"
                className="mb-1 block text-xs font-medium text-slate-700"
              >
                Pieces jointes (Images, PDF/TXT, Audio WAV/MP3/Transcript)
              </label>
              <input
                id="file-upload"
                type="file"
                multiple
                accept=".svg,.png,.jpg,.jpeg,.webp,.pdf,.txt,.wav,.mp3,.m4a,.ogg"
                onChange={(e) => setFiles(Array.from(e.target.files || []))}
                className="w-full rounded-lg border border-dashed border-slate-300 bg-slate-50 px-3 py-2 text-xs text-slate-600"
              />
              {files.length > 0 && (
                <div className="mt-2 space-y-2">
                  {imagePreviews.length > 0 && (
                    <div className="grid grid-cols-2 gap-2">
                      {imagePreviews.map((p) => (
                        <div
                          key={p.name}
                          className="overflow-hidden rounded-lg border border-slate-200 bg-slate-50 p-1.5"
                        >
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img
                            src={p.url}
                            alt={p.name}
                            className="h-24 w-full rounded bg-white object-contain"
                          />
                          <div className="mt-1 truncate font-mono text-[10px] text-slate-600">
                            {p.name} ({p.sizeKb} KB)
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                  <div className="flex flex-wrap items-center gap-1.5">
                    {files.map((f) => {
                      const kind = inferAttachmentType(f.name);
                      return (
                        <span
                          key={f.name}
                          className="inline-flex items-center gap-1 rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700"
                        >
                          {kind === "image" ? (
                            <ImageIcon className="h-3 w-3 text-blue-600" />
                          ) : kind === "audio" ? (
                            <FileAudio className="h-3 w-3 text-purple-600" />
                          ) : (
                            <FileText className="h-3 w-3 text-emerald-600" />
                          )}
                          {f.name} ({kind})
                        </span>
                      );
                    })}
                    <button
                      type="button"
                      onClick={() => setFiles([])}
                      className="rounded border border-slate-200 px-2 py-0.5 text-[11px] text-slate-600 hover:bg-slate-100"
                    >
                      Effacer
                    </button>
                  </div>
                </div>
              )}
            </div>

            <button
              type="submit"
              disabled={isRunning}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-blue-700 disabled:opacity-60"
            >
              <Upload className="h-4 w-4" />
              {isRunning ? "Traitement..." : "Uploader & Evaluer (4 Modalites)"}
            </button>
          </form>
        )}

        {activeError && (
          <div className="mt-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
            {activeError.message}
          </div>
        )}
      </section>

      {/* Right column: Decision & Letter output */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-7">
        {!lastResult || !d ? (
          <div className="flex h-full min-h-[300px] flex-col items-center justify-center text-center text-slate-400">
            <FileText className="mb-2 h-10 w-10 text-slate-300" />
            <p className="text-sm font-medium text-slate-600">
              Aucun dossier execute pour le moment
            </p>
            <p className="mt-1 max-w-sm text-xs">
              Selectionnez un dossier ou uploadez vos pieces a gauche pour
              lancer les 4 specialistes, l&apos;auditeur de coherence et
              l&apos;Arbitre Aveugle.
            </p>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Decision d&apos;Arbitrage — {d.claim_id}
                </h2>
                <p className="text-xs text-slate-500">
                  Latence totale : {lastResult.total_latency_ms.toFixed(1)} ms |
                  Cout LLM : ${lastResult.total_cost_usd.toFixed(5)}
                </p>
              </div>
              <button
                type="button"
                onClick={onInspectBlind}
                className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
              >
                Inspecter EvidenceStore & Arbitre Aveugle →
              </button>
            </div>

            {/* KPI Strip */}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <div className="text-[11px] font-medium text-slate-500">
                  Decision
                </div>
                <div className="mt-1">
                  <StatusBadge
                    label={d.decision}
                    tone={toneForDecision(d.decision)}
                  />
                </div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <div className="text-[11px] font-medium text-slate-500">
                  Routage
                </div>
                <div className="mt-1">
                  <StatusBadge label={d.route} tone={toneForRoute(d.route)} />
                </div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <div className="text-[11px] font-medium text-slate-500">
                  Risque Fraude
                </div>
                <div className="mt-1 flex items-center gap-1.5">
                  <StatusBadge
                    label={`${(d.fraud_score * 100).toFixed(0)}% (${d.fraud_risk})`}
                    tone={toneForRisk(d.fraud_risk)}
                  />
                </div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <div className="text-[11px] font-medium text-slate-500">
                  Montant Eligible
                </div>
                <div className="mt-1 text-base font-bold text-slate-900">
                  {d.eligible_amount_eur !== null
                    ? `${d.eligible_amount_eur.toFixed(0)} EUR`
                    : "N/A"}
                </div>
              </div>
            </div>

            {/* Explanation & Citations */}
            <div className="rounded-lg border border-blue-100 bg-blue-50/50 p-3.5">
              <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-blue-900">
                <CheckCircle2 className="h-4 w-4 text-blue-600" />
                Explication tracee & Citations verifiees
              </div>
              <p className="text-sm text-slate-800">{d.explanation}</p>
              <div className="mt-2.5 flex flex-wrap gap-1.5">
                {d.citations.map((cid) => (
                  <span
                    key={cid}
                    className={`rounded-md px-2 py-0.5 font-mono text-[11px] font-semibold ${
                      cid.startsWith("C-")
                        ? "bg-indigo-100 text-indigo-800"
                        : "bg-emerald-100 text-emerald-800"
                    }`}
                  >
                    {cid}
                  </span>
                ))}
              </div>
            </div>

            {/* Error states / fraud signals */}
            {(lastResult.error_states.length > 0 ||
              d.fraud_signals.length > 0) && (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="rounded-lg border border-slate-200 p-3">
                  <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-slate-700">
                    <ShieldAlert className="h-4 w-4 text-amber-600" />
                    Signaux de fraude (non accusatoires)
                  </div>
                  <ul className="space-y-1 text-xs text-slate-600">
                    {d.fraud_signals.map((sig, i) => (
                      <li key={i}>• {sig}</li>
                    ))}
                  </ul>
                </div>

                <div className="rounded-lg border border-slate-200 p-3">
                  <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-slate-700">
                    <AlertTriangle className="h-4 w-4 text-slate-500" />
                    Etats & Alertes Pipeline
                  </div>
                  {lastResult.error_states.length === 0 ? (
                    <p className="text-xs text-emerald-700">
                      Aucun etat d&apos;erreur signale.
                    </p>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {lastResult.error_states.map((st) => (
                        <StatusBadge key={st} label={st} tone="amber" />
                      ))}
                    </div>
                  )}
                  {lastResult.error_details.map((detail, idx) => (
                    <p key={idx} className="mt-1.5 text-xs text-slate-600">
                      {detail}
                    </p>
                  ))}
                </div>
              </div>
            )}

            {/* Draft letter */}
            <div>
              <div className="mb-1 text-xs font-semibold text-slate-700">
                Projet de lettre de sortie
              </div>
              <pre className="whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-3 font-sans text-xs leading-relaxed text-slate-700">
                {lastResult.draft_letter}
              </pre>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
