"use server";

// Runs on the Next.js server. A simulation never changes the claim or its decision.
import { simulate } from "@/lib/api";
import { buildScenario, type ScenarioInput } from "@/lib/simulator";
import type { CounterfactualResult } from "@/lib/types";

export type SimulationResult = { ok: true; result: CounterfactualResult } | { ok: false; reason: string };

export async function runSimulation(claimId: string, input: ScenarioInput): Promise<SimulationResult> {
  const scenario = buildScenario({
    incident_date: String(input?.incident_date ?? ""),
    incident_type: String(input?.incident_type ?? ""),
    repair_amount_eur: String(input?.repair_amount_eur ?? ""),
    deductible_eur: String(input?.deductible_eur ?? ""),
    evidence_complete: input?.evidence_complete === "true" || input?.evidence_complete === "false" ? input.evidence_complete : "",
    verify: typeof input?.verify === "object" && input.verify !== null ? input.verify : {},
  });
  if (!scenario.ok) return { ok: false, reason: scenario.error };
  const res = await simulate(claimId, scenario.body);
  return res.ok ? { ok: true, result: res.data } : { ok: false, reason: res.reason };
}
