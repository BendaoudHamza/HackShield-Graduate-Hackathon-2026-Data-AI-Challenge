import Link from "next/link";
import { ArrowLeft } from "lucide-react";

import { EvidenceCard } from "@/components/evidence/evidence-card";
import { ConsistencyPanel } from "@/components/evidence/consistency-panel";
import { EvidenceGraph } from "@/components/investigation/evidence-graph";
import { RiskAssessment } from "@/components/investigation/risk-assessment";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { getEvidenceStore, getFraudAssessment, getInvestigationGraph } from "@/lib/api";
import { SOURCE_LABELS, groupBySource } from "@/lib/evidence";

const REASONS = {
  not_found: "No claim with this ID was found.",
  pending: "The claim exists but its evidence has not been published yet.",
  unavailable: "The backend is unavailable. Try again later.",
  invalid: "This is not a valid claim ID.",
  not_assessed: "Not assessed yet.",
} as const;

export default async function ClaimPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ tab?: string }>;
}) {
  const { id } = await params;
  const { tab } = await searchParams;
  const claimId = decodeURIComponent(id);
  const [result, fraud, graph] = await Promise.all([
    getEvidenceStore(claimId),
    getFraudAssessment(claimId),
    getInvestigationGraph(claimId),
  ]);

  const back = (
    <Link href="/" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
      <ArrowLeft className="size-4" aria-hidden /> All claims
    </Link>
  );

  if (!result.ok) {
    return (
      <div className="space-y-4">
        {back}
        <h1 className="font-mono text-xl">{claimId}</h1>
        <p className="rounded-md border border-dashed p-6 text-sm text-muted-foreground">{REASONS[result.reason]}</p>
      </div>
    );
  }

  const store = result.data;
  const groups = groupBySource(store.evidences);

  return (
    <div className="space-y-6">
      {back}
      <header className="flex flex-wrap items-center gap-3">
        <h1 className="break-all font-mono text-2xl font-semibold">{store.claim_id}</h1>
        <Badge variant="outline">{store.domain}</Badge>
        <span className="text-sm text-muted-foreground">{store.evidences.length} evidence items</span>
      </header>

      <Tabs defaultValue={tab === "graph" ? "graph" : "evidence"} className="space-y-4">
        <TabsList>
          <TabsTrigger value="evidence">Evidence</TabsTrigger>
          <TabsTrigger value="graph">Investigation graph</TabsTrigger>
        </TabsList>

        <TabsContent value="evidence">
          <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
            <div className="space-y-6">
              {groups.length === 0 && (
                <p className="rounded-md border border-dashed p-6 text-sm text-muted-foreground">No evidence recorded.</p>
              )}
              {groups.map(([source, items]) => (
                <section key={source} className="space-y-3">
                  <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
                    {SOURCE_LABELS[source]} <span className="font-normal">({items.length})</span>
                  </h2>
                  {items.map((ev) => (
                    <EvidenceCard key={ev.evidence_id} evidence={ev} />
                  ))}
                </section>
              ))}
            </div>
            <aside className="space-y-4">
              {fraud.ok ? (
                <RiskAssessment assessment={fraud.data} />
              ) : (
                <Card>
                  <CardHeader>
                    <CardTitle>Risk indicators</CardTitle>
                    <CardDescription>{REASONS[fraud.reason]}</CardDescription>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">
                    The snapshot&apos;s own fraud field is not shown: it can hold a placeholder score.
                  </CardContent>
                </Card>
              )}
              <ConsistencyPanel consistency={store.consistency} />
            </aside>
          </div>
        </TabsContent>

        <TabsContent value="graph">
          {graph.ok ? (
            <EvidenceGraph graph={graph.data} />
          ) : (
            <p className="rounded-md border border-dashed p-6 text-sm text-muted-foreground">
              Investigation graph: {REASONS[graph.reason]}
            </p>
          )}
        </TabsContent>
      </Tabs>
    </div>
  );
}
