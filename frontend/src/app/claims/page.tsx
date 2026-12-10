"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { ApiNotice, Button, Empty, Loading, PageHeader, Panel, StateBadge } from "@/components/ui";
import { api } from "@/lib/api/client";

const fmt = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" });

export default function ClaimsPage() {
  const claims = useQuery({ queryKey: ["claims"], queryFn: api.listClaims, refetchInterval: 10_000 });
  const list = [...(claims.data ?? [])].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  return (
    <>
      <PageHeader
        title="Tous les dossiers"
        actions={
          <Link href="/claims/new">
            <Button>Déclarer un sinistre</Button>
          </Link>
        }
      />
      <Panel>
        {claims.isPending && <Loading />}
        {claims.isError && <ApiNotice error={claims.error} what="la liste des dossiers" />}
        {claims.data && list.length === 0 && <Empty title="Aucun dossier enregistré" />}
        {list.length > 0 && (
          <table className="w-full text-sm">
            <caption className="sr-only">Dossiers de sinistre</caption>
            <thead>
              <tr className="border-b border-line text-left text-ink-faint">
                <th className="pb-2 font-normal">Dossier</th>
                <th className="pb-2 font-normal">État</th>
                <th className="pb-2 font-normal">Revue humaine</th>
                <th className="pb-2 font-normal">Mis à jour</th>
              </tr>
            </thead>
            <tbody>
              {list.map((c) => (
                <tr key={c.claim_id} className="border-b border-line last:border-0">
                  <td className="py-2.5">
                    <Link className="font-mono text-ink hover:text-evidence" href={`/claims/${encodeURIComponent(c.claim_id)}`}>
                      {c.claim_id}
                    </Link>
                  </td>
                  <td>
                    <StateBadge state={c.state} />
                  </td>
                  <td className="text-ink-soft">{c.needs_human_review ? "requise" : "non"}</td>
                  <td className="text-ink-soft tabular-nums">{fmt.format(new Date(c.updated_at))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
    </>
  );
}
