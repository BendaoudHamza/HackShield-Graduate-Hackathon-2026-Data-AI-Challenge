"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, FilePlus2, ListChecks, Search } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { Card, Hero, Pills } from "@/components/stitch";
import { ApiNotice, Empty, Loading, StateBadge } from "@/components/ui";
import { api, type ClaimSummary } from "@/lib/api/client";

const fmt = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" });

type Filter = "all" | "official" | "review" | "completed" | "failed";
const MATCH: Record<Filter, (c: ClaimSummary) => boolean> = {
  all: () => true,
  official: (c) => c.claim_id.startsWith("CLM-SYN-"),
  review: (c) => c.state === "needs_human_review" || c.state === "fraud_review",
  completed: (c) => c.state === "completed",
  failed: (c) => c.state === "failed",
};

export default function ClaimsPage() {
  const claims = useQuery({ queryKey: ["claims"], queryFn: api.listClaims, refetchInterval: 10_000 });
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const all = useMemo(() => [...(claims.data ?? [])].sort((a, b) => b.updated_at.localeCompare(a.updated_at)), [claims.data]);
  const count = (f: Filter) => all.filter(MATCH[f]).length;
  const q = query.trim().toLowerCase();
  const list = all.filter((c) => MATCH[filter](c) && (!q || c.claim_id.toLowerCase().includes(q) || c.domain.toLowerCase().includes(q)));

  return (
    <>
      <Hero
        eyebrow="Gestion des sinistres automobile"
        title="Tous les dossiers"
        intro="Chaque dossier enregistré dans la base, avec son état réel : traité automatiquement, en revue humaine ou en revue fraude."
        actions={
          <Link href="/claims/new" className="lift inline-flex items-center gap-2 rounded-full bg-white px-5 py-2.5 text-sm font-semibold text-[#00008f] shadow-[0_8px_24px_-10px_rgb(34_211_238/60%)] hover:bg-white/90">
            <FilePlus2 className="size-4" aria-hidden /> Déclarer un sinistre
          </Link>
        }
        metrics={
          claims.data
            ? [
                { label: "Dossiers", value: all.length },
                { label: "Traités", value: count("completed") },
                { label: "En revue", value: count("review"), hint: "humaine ou fraude" },
                { label: "En échec", value: count("failed") },
              ]
            : undefined
        }
      />

      <Card title="Dossiers de sinistre" icon={ListChecks} aside={claims.data ? `${list.length} affiché${list.length > 1 ? "s" : ""} sur ${all.length}` : undefined} bodyClassName="p-0">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3">
          <Pills
            label="Filtrer les dossiers"
            value={filter}
            onChange={setFilter}
            options={[
              { id: "all", label: "Tous", count: all.length },
              { id: "official", label: "Scénarios SYN", count: count("official") },
              { id: "review", label: "En revue", count: count("review") },
              { id: "completed", label: "Traités", count: count("completed") },
              { id: "failed", label: "En échec", count: count("failed") },
            ]}
          />
          <label className="relative block w-full sm:w-64">
            <span className="sr-only">Rechercher un dossier</span>
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-ink-faint" aria-hidden />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Rechercher un dossier…"
              className="w-full rounded-[10px] border border-line-strong/70 bg-paper py-2 pl-9 pr-3 text-sm text-ink placeholder:text-ink-faint focus:border-evidence focus:bg-panel focus:outline-none"
            />
          </label>
        </div>
        <div className="p-5">
          {claims.isPending && <Loading />}
          {claims.isError && <ApiNotice error={claims.error} what="la liste des dossiers" />}
          {claims.data && all.length === 0 && <Empty title="Aucun dossier enregistré" />}
          {all.length > 0 && list.length === 0 && <Empty title="Aucun dossier ne correspond à ce filtre" />}
          {list.length > 0 && (
            <div className="relative -mx-5 -my-5 overflow-x-auto">
              <table className="w-full min-w-[560px] text-sm">
                <caption className="sr-only">Dossiers de sinistre</caption>
                <thead>
                  <tr className="border-b border-line text-left font-mono text-[0.66rem] uppercase tracking-[0.1em] text-ink-faint">
                    <th className="px-5 py-2.5 font-normal">Dossier</th>
                    <th className="px-5 py-2.5 font-normal">État</th>
                    <th className="px-5 py-2.5 font-normal">Revue humaine</th>
                    <th className="px-5 py-2.5 font-normal">Mis à jour</th>
                    <th className="px-5 py-2.5 font-normal"><span className="sr-only">Ouvrir</span></th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((c, i) => (
                    <tr key={c.claim_id} className="row-in group border-b border-line last:border-0 hover:bg-paper/70" style={{ animationDelay: `${Math.min(i, 12) * 30}ms` }}>
                      <td className="px-5 py-3">
                        <Link className="font-mono font-medium text-axa hover:text-evidence" href={`/claims/${encodeURIComponent(c.claim_id)}`}>
                          {c.claim_id}
                        </Link>
                        <span className="ml-2 text-xs text-ink-faint">{c.domain}</span>
                      </td>
                      <td className="px-5 py-3">
                        <StateBadge state={c.state} />
                      </td>
                      <td className="px-5 py-3 text-ink-soft">{c.needs_human_review ? "requise" : "non"}</td>
                      <td className="px-5 py-3 tabular-nums text-ink-soft">{fmt.format(new Date(c.updated_at))}</td>
                      <td className="px-5 py-3 text-right">
                        <Link href={`/claims/${encodeURIComponent(c.claim_id)}`} aria-hidden tabIndex={-1} className="inline-flex text-ink-faint group-hover:text-evidence">
                          <ArrowRight className="size-4" />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Card>
    </>
  );
}
