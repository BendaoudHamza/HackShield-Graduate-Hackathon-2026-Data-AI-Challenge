import Link from "next/link";
import { ArrowLeft, FileText } from "lucide-react";

import { EvidenceCard } from "@/components/evidence/evidence-card";
import { ConsistencyPanel } from "@/components/evidence/consistency-panel";
import { DecisionSummary } from "@/components/decision/decision-summary";
import { ReviewForm, type CitationOption } from "@/components/decision/review-form";
import { AddEvidence } from "@/components/decision/add-evidence";
import { CustomerLetter } from "@/components/decision/customer-letter";
import { SimulatorPanel } from "@/components/decision/simulator-panel";
import { VersionHistory } from "@/components/decision/version-history";
import { ProcessingTimeline } from "@/components/timeline/processing-timeline";
import { ChatPanel } from "@/components/investigation/chat-panel";
import { EvidenceGraph } from "@/components/investigation/evidence-graph";
import { RiskAssessment } from "@/components/investigation/risk-assessment";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  dataMode,
  getEvidenceStore,
  getChat,
  getFraudAssessment,
  getHistory,
  getInvestigationGraph,
  getRecordedEvents,
  getRecordedSimulation,
  getReview,
  getVersionEvidence,
} from "@/lib/api";
import { SOURCE_LABELS, groupBySource } from "@/lib/evidence";

const REASONS = {
  not_found: "No claim with this ID was found.",
  pending: "The claim exists but its evidence has not been published yet.",
  unavailable: "The backend is unavailable. Try again later.",
  invalid: "This is not a valid claim ID.",
  not_assessed: "Not assessed yet.",
  forbidden: "Access denied: the frontend server's investigator credential does not cover this claim.",
} as const;

const TABS = ["timeline", "evidence", "decision", "chat", "graph"] as const;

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
  const [result, fraud, graph, review, history, recorded, chat, recordedSimulation] = await Promise.all([
    getEvidenceStore(claimId),
    getFraudAssessment(claimId),
    getInvestigationGraph(claimId),
    getReview(claimId),
    getHistory(claimId),
    getRecordedEvents(claimId),
    getChat(claimId),
    getRecordedSimulation(claimId),
  ]);
  // Citations must come from the packet the current decision version was made from.
  const packet = review.ok ? await getVersionEvidence(claimId, review.data.version) : null;

  const back = (
    <Link href="/" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
      <ArrowLeft className="size-4" aria-hidden /> All claims
    </Link>
  );

  // A claim still being processed has no evidence yet: show its timeline instead of an error.
  const processing = !result.ok && result.reason === "pending";
  if (!result.ok && !review.ok && !processing) {
    return (
      <div className="space-y-4">
        {back}
        <h1 className="font-mono text-xl">{claimId}</h1>
        <p className="rounded-md border border-dashed p-6 text-sm text-muted-foreground">{REASONS[result.reason]}</p>
      </div>
    );
  }

  const store = result.ok ? result.data : null;
  const groups = store ? groupBySource(store.evidences) : [];
  const packetEvidence = packet?.ok ? packet.data.evidences : [];
  const byId = new Map(packetEvidence.map((ev) => [ev.evidence_id, ev]));
  const citationOptions: CitationOption[] = review.ok
    ? [...new Set([...review.data.automated_recommendation.citations, ...byId.keys()])].map((id) => ({
        id,
        label: byId.get(id)?.claim ?? null,
        source: byId.get(id)?.source_type ?? null,
      }))
    : [];
  const live = dataMode() === "live";
  const hasTimeline = live || recorded !== null;
  const requested = TABS.find(
    (t) => t === tab && (t !== "timeline" || hasTimeline) && (t !== "chat" || review.ok),
  );
  const initialTab = requested ?? (store ? "evidence" : review.ok ? "decision" : "timeline");

  return (
    <div className="space-y-6">
      {back}
      <header className="flex flex-wrap items-center gap-3">
        <h1 className="break-all font-mono text-2xl font-semibold">{claimId}</h1>
        {store && <Badge variant="outline">{store.domain}</Badge>}
        {store && <span className="text-sm text-muted-foreground">{store.evidences.length} evidence items</span>}
        <Link
          href={`/claims/${encodeURIComponent(claimId)}/report`}
          className="ml-auto inline-flex items-center gap-1 rounded-md border px-3 py-1.5 text-sm hover:bg-muted"
        >
          <FileText className="size-4" aria-hidden /> Report
        </Link>
      </header>

      <Tabs defaultValue={initialTab} className="space-y-4">
        <TabsList>
          {hasTimeline && <TabsTrigger value="timeline">Processing</TabsTrigger>}
          <TabsTrigger value="evidence">Evidence</TabsTrigger>
          <TabsTrigger value="decision">Decision &amp; review</TabsTrigger>
          {review.ok && <TabsTrigger value="chat">Ask</TabsTrigger>}
          <TabsTrigger value="graph">Investigation graph</TabsTrigger>
        </TabsList>

        {hasTimeline && (
          <TabsContent value="timeline">
            <ProcessingTimeline claimId={claimId} recorded={recorded} />
          </TabsContent>
        )}

        <TabsContent value="evidence">
          {!result.ok || !store ? (
            <p className="rounded-md border border-dashed p-6 text-sm text-muted-foreground">
              Evidence: {REASONS[result.ok ? "not_found" : result.reason]}
            </p>
          ) : (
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
          )}
        </TabsContent>

        <TabsContent value="decision">
          {review.ok ? (
            <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
              <div className="space-y-4">
                <DecisionSummary
                  review={review.data}
                  packet={byId}
                  signals={fraud.ok ? fraud.data.signal_details : undefined}
                />
                <SimulatorPanel
                  claimId={claimId}
                  evidences={packetEvidence}
                  recorded={recordedSimulation}
                  readOnly={!live}
                />
              </div>
              <aside className="space-y-4">
                <ReviewForm
                  claimId={claimId}
                  version={review.data.version}
                  options={citationOptions}
                  preselected={review.data.automated_recommendation.citations}
                  readOnly={!live}
                />
                <CustomerLetter claimId={claimId} />
                <AddEvidence claimId={claimId} version={review.data.version} readOnly={!live} />
                {history.ok && <VersionHistory versions={history.data} />}
              </aside>
            </div>
          ) : (
            <p className="rounded-md border border-dashed p-6 text-sm text-muted-foreground">
              Decision: {REASONS[review.reason]}
            </p>
          )}
        </TabsContent>

        {review.ok && (
          <TabsContent value="chat">
            <div className="max-w-3xl">
              <ChatPanel claimId={claimId} initial={chat.ok ? chat.data : []} readOnly={!live} />
            </div>
          </TabsContent>
        )}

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
