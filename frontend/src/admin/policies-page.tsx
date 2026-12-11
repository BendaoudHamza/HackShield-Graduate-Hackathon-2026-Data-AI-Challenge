"use client";

import { useState, type FormEvent } from "react";

import { Notice } from "@/portal/ui";

import { addPolicy, listContracts, listPolicies, type ContractVersion } from "./api";
import { useRole } from "./role";
import {
  AdminOnly, Badge, Card, GUARANTEE_LABEL, LoadState, PageTitle, buttonClass, fieldClass, money, period, primaryClass, useLoad,
} from "./ui";

const PRODUCTS = ["auto-basic", "auto-standard", "auto-premium"];

/** Every policy, and for the Admin a form to add one. A policy is never edited. */
export function PoliciesPage() {
  const role = useRole();
  const policies = useLoad("policies", listPolicies);
  const contracts = useLoad("contracts", listContracts);
  const [adding, setAdding] = useState(false);
  const [added, setAdded] = useState<string | null>(null);

  return (
    <div className="mx-auto max-w-[1280px]">
      <PageTitle
        title="Policies"
        sub="Each customer's contract: dates, guarantees, deductible, and the general conditions it was signed under."
        actions={role === "admin" ? !adding && (
          <button type="button" className={primaryClass} onClick={() => { setAdding(true); setAdded(null); }}>Add a policy</button>
        ) : <AdminOnly what="Adding a policy" />}
      />
      {added && <div className="mb-5"><Notice tone="ok">Policy {added} added. The customer portal can use it now.</Notice></div>}
      {adding && contracts.data && (
        <div className="mb-6">
          <NewPolicyForm
            versions={contracts.data}
            onCancel={() => setAdding(false)}
            onAdded={(id) => { setAdding(false); setAdded(id); policies.reload(); }}
          />
        </div>
      )}
      {policies.loading || policies.error ? <LoadState error={policies.error} /> : (
        <div className="relative overflow-x-auto rounded-[var(--radius-card)] border border-line bg-surface">
          <table className="w-full min-w-[860px] text-left text-[15px]">
            <thead className="border-b border-line bg-paper-2/50 text-[13px] font-semibold tracking-wide text-ink-3">
              <tr>
                <th className="px-4 py-3">Policy</th><th className="px-4 py-3">Active</th><th className="px-4 py-3">Guarantees</th>
                <th className="px-4 py-3 text-right">Deductible</th><th className="px-4 py-3">Conditions</th><th className="px-4 py-3 text-right">Claims</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {policies.data?.map((p) => (
                <tr key={p.policy_id} className="align-top">
                  <td className="px-4 py-3"><div className="font-semibold">{p.policy_id}</div><div className="text-[13px] text-ink-3">{p.product ?? "—"}</div></td>
                  <td className="whitespace-nowrap px-4 py-3 text-[14px]">{period(p.effective_from, p.effective_to)}</td>
                  <td className="px-4 py-3"><span className="flex flex-wrap gap-1.5">{p.coverage.map((g) => <Badge key={g}>{GUARANTEE_LABEL[g] ?? g}</Badge>)}</span></td>
                  <td className="px-4 py-3 text-right tabular-nums">{money(p.deductible_eur)}</td>
                  <td className="px-4 py-3 text-[14px]">Version {p.contract_version}</td>
                  <td className="px-4 py-3 text-right tabular-nums">{p.claim_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** The add-policy form. The API checks it again and gives the reason when it refuses. */
function NewPolicyForm({ versions, onCancel, onAdded }: {
  versions: ContractVersion[]; onCancel: () => void; onAdded: (policyId: string) => void;
}) {
  const year = new Date().getFullYear();
  const [policyId, setPolicyId] = useState("");
  const [product, setProduct] = useState(PRODUCTS[1]);
  const [from, setFrom] = useState(`${year}-01-01`);
  const [to, setTo] = useState(`${year}-12-31`);
  const [coverage, setCoverage] = useState<string[]>(["collision_damage"]);
  const [deductible, setDeductible] = useState("300");
  const [version, setVersion] = useState(String(versions[0]?.version ?? 1)); // newest first
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  function submit(event: FormEvent) {
    event.preventDefault();
    setProblem(null);
    setSaving(true);
    addPolicy({ policy_id: policyId.trim(), product, effective_from: from, effective_to: to, coverage,
                deductible_eur: Number(deductible), contract_version: Number(version) })
      .then((p) => onAdded(p.policy_id))
      .catch((e: Error) => setProblem(e.message))
      .finally(() => setSaving(false));
  }

  return (
    <Card title="Add a policy" sub="It is usable by the customer portal as soon as it is saved. It cannot be edited afterwards.">
      <form onSubmit={submit} className="grid gap-4 md:grid-cols-3">
        <label className="block text-[14px] font-medium text-ink-2">Policy id
          <input required value={policyId} onChange={(e) => setPolicyId(e.target.value)} placeholder="POL-2026-0001"
                 pattern="[A-Za-z0-9\-]{3,40}" className={`${fieldClass} mt-1`} />
        </label>
        <label className="block text-[14px] font-medium text-ink-2">Product
          <select value={product} onChange={(e) => setProduct(e.target.value)} className={`${fieldClass} mt-1`}>
            {PRODUCTS.map((p) => <option key={p}>{p}</option>)}
          </select>
        </label>
        <label className="block text-[14px] font-medium text-ink-2">General conditions
          <select value={version} onChange={(e) => setVersion(e.target.value)} className={`${fieldClass} mt-1`}>
            {versions.map((v) => <option key={v.version} value={v.version}>Version {v.version} · {v.title}</option>)}
          </select>
        </label>
        <label className="block text-[14px] font-medium text-ink-2">Active from
          <input type="date" required value={from} onChange={(e) => setFrom(e.target.value)} className={`${fieldClass} mt-1`} />
        </label>
        <label className="block text-[14px] font-medium text-ink-2">Active until
          <input type="date" required value={to} onChange={(e) => setTo(e.target.value)} className={`${fieldClass} mt-1`} />
        </label>
        <label className="block text-[14px] font-medium text-ink-2">Deductible (EUR)
          <input type="number" min={0} step={50} required value={deductible} onChange={(e) => setDeductible(e.target.value)}
                 className={`${fieldClass} mt-1`} />
        </label>
        <fieldset className="md:col-span-3">
          <legend className="text-[14px] font-medium text-ink-2">Guarantees</legend>
          <div className="mt-2 flex flex-wrap gap-3">
            {Object.entries(GUARANTEE_LABEL).map(([value, label]) => (
              <label key={value} className="flex items-center gap-2 rounded-[var(--radius-field)] border border-line-2 px-3 py-2 text-[14px]">
                <input type="checkbox" checked={coverage.includes(value)}
                       onChange={(e) => setCoverage(e.target.checked ? [...coverage, value] : coverage.filter((c) => c !== value))} />
                {label}
              </label>
            ))}
          </div>
        </fieldset>
        {problem && <div className="md:col-span-3"><Notice tone="error">{problem}</Notice></div>}
        <div className="flex gap-2 md:col-span-3">
          <button type="submit" className={primaryClass} disabled={saving || coverage.length === 0}>{saving ? "Saving…" : "Save the policy"}</button>
          <button type="button" className={buttonClass} onClick={onCancel}>Cancel</button>
        </div>
      </form>
    </Card>
  );
}
