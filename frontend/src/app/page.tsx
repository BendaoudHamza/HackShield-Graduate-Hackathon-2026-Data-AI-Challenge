"use client";

import { useQuery } from "@tanstack/react-query";
import {
  BarChart3,
  Cpu,
  EyeOff,
  FileCheck2,
  Shield,
  UserCheck,
} from "lucide-react";
import React, { useState } from "react";

import { BlindArbitratorView } from "@/components/BlindArbitratorView";
import { ClaimWorkbench } from "@/components/ClaimWorkbench";
import { EvalDashboard } from "@/components/EvalDashboard";
import { HumanReviewPortal } from "@/components/HumanReviewPortal";
import { getHealthReady, probeFreellmapi } from "@/lib/api";
import type { PipelineResult } from "@/lib/types";

type TabId = "workbench" | "blind" | "review" | "eval";

const TABS: { id: TabId; label: string; icon: React.ReactNode }[] = [
  {
    id: "workbench",
    label: "1. Portail Client & Perturbations",
    icon: <FileCheck2 className="h-4 w-4" />,
  },
  {
    id: "blind",
    label: "2. EvidenceStore & Arbitre Aveugle",
    icon: <EyeOff className="h-4 w-4" />,
  },
  {
    id: "review",
    label: "3. Portail Agent (Revue Humaine)",
    icon: <UserCheck className="h-4 w-4" />,
  },
  {
    id: "eval",
    label: "4. Evaluation & LLMOps",
    icon: <BarChart3 className="h-4 w-4" />,
  },
];

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<TabId>("workbench");
  const [lastResult, setLastResult] = useState<PipelineResult | null>(null);

  const healthQuery = useQuery({
    queryKey: ["health-ready"],
    queryFn: getHealthReady,
  });

  const probeQuery = useQuery({
    queryKey: ["freellmapi-probe"],
    queryFn: probeFreellmapi,
  });

  const health = healthQuery.data;
  const gateway = probeQuery.data;

  return (
    <div className="min-h-screen bg-slate-50">
      {/* Header */}
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-600 text-white shadow-sm">
              <Shield className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-slate-900">
                VeriClaim — Team Nexora-Ai
              </h1>
              <p className="text-xs text-slate-500">
                Explainable AI Prototype for Automobile Insurance Claim
                Processing & Fraud Detection
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            {/* FreeLLMAPI Gateway Probe Badge */}
            <button
              type="button"
              onClick={() => probeQuery.refetch()}
              title="Cliquer pour sonder la passerelle FreeLLMAPI"
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-medium transition ${
                gateway?.ready
                  ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                  : gateway?.reachable
                    ? "border-amber-200 bg-amber-50 text-amber-800"
                    : "border-slate-200 bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}
            >
              <Cpu className="h-3.5 w-3.5" />
              {gateway?.ready
                ? `FreeLLMAPI: ${gateway.ready_upstreams} upstreams prets`
                : gateway?.reachable
                  ? `FreeLLMAPI: ${gateway.reason || "non pret"}`
                  : "FreeLLMAPI: veille (fallback offline)"}
            </button>

            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-medium ${
                healthQuery.isError
                  ? "border-rose-200 bg-rose-50 text-rose-700"
                  : health?.online_llm_enabled
                    ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                    : "border-blue-200 bg-blue-50 text-blue-700"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  healthQuery.isError
                    ? "bg-rose-500"
                    : health?.online_llm_enabled
                      ? "bg-emerald-500"
                      : "bg-blue-500"
                }`}
              />
              {healthQuery.isError
                ? "API Hors ligne (lancer vericlaim serve-api)"
                : health?.online_llm_enabled
                  ? `Online (${health.llm_model})`
                  : "Mode Deterministe Offline (pret)"}
            </span>
          </div>
        </div>

        {/* Navigation Tabs */}
        <nav
          aria-label="Sections VeriClaim"
          className="mx-auto max-w-7xl px-4 sm:px-6"
        >
          <div role="tablist" className="flex flex-wrap gap-1">
            {TABS.map((tab) => {
              const selected = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  role="tab"
                  aria-selected={selected}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`inline-flex items-center gap-2 border-b-2 px-4 py-3 text-xs font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 ${
                    selected
                      ? "border-blue-600 text-blue-600"
                      : "border-transparent text-slate-500 hover:border-slate-300 hover:text-slate-800"
                  }`}
                >
                  {tab.icon}
                  {tab.label}
                </button>
              );
            })}
          </div>
        </nav>
      </header>

      {/* Main Content */}
      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        {activeTab === "workbench" && (
          <ClaimWorkbench
            lastResult={lastResult}
            onResult={(res) => setLastResult(res)}
            onInspectBlind={() => setActiveTab("blind")}
          />
        )}
        {activeTab === "blind" && <BlindArbitratorView result={lastResult} />}
        {activeTab === "review" && <HumanReviewPortal />}
        {activeTab === "eval" && <EvalDashboard />}
      </main>
    </div>
  );
}
