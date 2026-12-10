import '@carbon/charts-react/styles.css';
import {
  GroupedBarChart,
  HeatmapChart,
  HistogramChart,
  ScaleTypes,
  SimpleBarChart,
  type BarChartOptions,
  type HeatmapChartOptions,
  type HistogramChartOptions,
} from '@carbon/charts-react';
import {
  Accordion,
  AccordionItem,
  Column,
  Grid,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Tag,
} from '@carbon/react';
import { DemoDataTag, ErrorBlock, LoadingBlock, PageHeading } from '../components/common';
import { useFetch, useFocusHeading } from '../hooks';

/* eslint-disable @typescript-eslint/no-explicit-any */
type Any = any;

interface MetricsResponse {
  metrics: Any;
  model_comparison: Any;
  vision_test: Any;
  llm_writer: Any;
  synthetic: Any;
}

const pct = (v: number | null | undefined, digits = 1) =>
  v === null || v === undefined ? '-' : `${(v * 100).toFixed(digits).replace(/\.0$/, '')}%`;

const ROUTES = ['automatic', 'human_review', 'fraud_review'];
const ROUTE_NAMES: Record<string, string> = { automatic: 'Automatic', human_review: 'Human review', fraud_review: 'Fraud review' };

function Kpi({ value, label, note }: { value: string; label: string; note?: string }) {
  return (
    <div className="vc-kpi">
      <div className="vc-kpi__value">{value}</div>
      <div className="vc-kpi__label">{label}</div>
      {note && <div className="vc-helper" style={{ marginTop: '0.25rem' }}>{note}</div>}
    </div>
  );
}

function DataView({ caption, columns, rows }: { caption: string; columns: string[]; rows: (string | number)[][] }) {
  return (
    <Accordion align="start" size="sm">
      <AccordionItem title="Show the data as a table">
        <Table size="sm" aria-label={caption}>
          <TableHead>
            <TableRow>
              {columns.map((c) => (
                <TableHeader key={c}>{c}</TableHeader>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {rows.map((r, i) => (
              <TableRow key={i}>
                {r.map((c, j) => (
                  <TableCell key={j}>{c}</TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </AccordionItem>
    </Accordion>
  );
}

function ChartCard({ title, description, children }: { title: string; description: string; children: React.ReactNode }) {
  const id = title.toLowerCase().replace(/[^a-z0-9]+/g, '-');
  return (
    <section className="vc-card" aria-labelledby={id}>
      <h2 className="vc-subtitle" id={id} style={{ marginBottom: '0.25rem' }}>
        {title}
      </h2>
      <p className="vc-helper" style={{ marginBottom: '1rem' }}>
        {description}
      </p>
      {children}
    </section>
  );
}

const noTruncate = { type: 'none' };
const base = {
  theme: 'g10' as Any,
  height: '320px',
  toolbar: { enabled: true },
  locale: { code: 'en-GB', number: (v: number) => v.toLocaleString('en-GB') },
  legend: { truncation: noTruncate },
};

export default function Evaluation() {
  const res = useFetch<MetricsResponse>('/api/metrics');
  const headingRef = useFocusHeading(null);
  const m = res.data?.metrics;

  if (res.loading) return <LoadingBlock label="Loading the evaluation results..." />;
  if (res.error) return <ErrorBlock message={res.error} />;
  if (!m || !m.decisions) return <ErrorBlock message="results/metrics.json is missing. Run: python -m vericlaim evaluate" />;

  const v1 = m.decisions.hidden_v1;
  const v2 = m.decisions.hidden_v2;
  const old = m.baseline_v1?.decisions;
  const syn = res.data?.synthetic;
  const pert = m.perturbations;
  const ops = m.operations;

  // Route confusion matrix (hidden v2).
  const confusion: { group: string; key: string; value: number }[] = [];
  for (const exp of ROUTES)
    for (const got of ROUTES)
      confusion.push({ group: ROUTE_NAMES[exp], key: ROUTE_NAMES[got], value: v2.route_confusion?.[exp]?.[got] ?? 0 });

  // Fraud score histogram (hidden v2) with the pipeline thresholds.
  const scores: { claim_id: string; score: number; expected_positive: boolean }[] = v2.fraud?.scores ?? [];
  const histData = scores.map((s) => ({
    group: s.expected_positive ? 'Expected: fraud review' : 'Expected: other routes',
    value: s.score,
  }));
  const thresholds = [
    { value: 0.25, label: 'Medium risk from 0.25', fillColor: '#525252' },
    { value: 0.5, label: 'High risk from 0.50', fillColor: '#161616' },
  ];
  const binCounts = Array.from({ length: 10 }, (_, i) => {
    const lo = i / 10;
    const inBin = scores.filter((s) => s.score >= lo && (i === 9 ? s.score <= 1 : s.score < lo + 0.1));
    return [`${lo.toFixed(1)} to ${(lo + 0.1).toFixed(1)}`, inBin.filter((s) => !s.expected_positive).length, inBin.filter((s) => s.expected_positive).length];
  });

  // Latency per step (mean ms, all evaluation runs).
  const perStep = Object.entries(ops.per_step_ms ?? {}) as [string, { mean: number; p95: number; n: number }][];
  const latencyData = perStep.map(([name, s]) => ({ group: 'Mean latency (ms)', key: name, value: s.mean }));

  // Per-class AP (VehiDE test split, shipped model).
  const perClass = Object.entries(m.vision?.per_class ?? {}) as [string, { ap50: number; ap50_95: number }][];
  const apData = perClass.flatMap(([cls, s]) => [
    { group: 'AP50', key: cls.replace('_', ' '), value: s.ap50 },
    { group: 'AP50-95', key: cls.replace('_', ' '), value: s.ap50_95 },
  ]);

  // Detector comparison on the VehiDE TEST split only. A run still training shows no number at all
  // (never a partial-epoch value); a finished run without test metrics yet shows "pending".
  const models: Any[] = res.data?.model_comparison?.models ?? [];
  const training = (x: Any) => x.status !== 'complete';
  const tested = models.filter((x) => !training(x) && x.test);
  const modelData = tested.flatMap((x) => [
    { group: 'mAP50', key: x.label, value: x.test.mAP50 },
    { group: 'mAP50-95', key: x.label, value: x.test.mAP50_95 },
  ]);
  const testCell = (x: Any, key: string) => (training(x) ? '-' : x.test ? Number(x.test[key]).toFixed(3) : 'pending');
  const modelStatus = (x: Any) =>
    training(x) ? 'Training in progress' : x.test ? 'Complete, tested' : 'Complete, test-split numbers pending';

  const heatOptions: HeatmapChartOptions = {
    ...base,
    title: 'Route confusion, hidden set v2',
    axes: {
      bottom: { title: 'Predicted route', mapsTo: 'key', scaleType: ScaleTypes.LABELS },
      left: { title: 'Expected route', mapsTo: 'group', scaleType: ScaleTypes.LABELS },
    },
    heatmap: { colorLegend: { title: 'Claims' } },
  };
  const histOptions: HistogramChartOptions = {
    ...base,
    title: 'Fraud score distribution, hidden set v2',
    axes: {
      bottom: { title: 'Fraud risk score', mapsTo: 'value', bins: Array.from({ length: 21 }, (_, i) => i / 20), limitDomainToBins: true, thresholds },
      left: { title: 'Claims', scaleType: ScaleTypes.LINEAR, stacked: true, binned: true },
    },
  };
  const latencyOptions: BarChartOptions = {
    ...base,
    height: '420px',
    title: 'Mean latency per pipeline step (ms)',
    axes: {
      left: { mapsTo: 'key', scaleType: ScaleTypes.LABELS, title: 'Step' },
      bottom: { mapsTo: 'value', title: 'Milliseconds (mean)' },
    },
    legend: { enabled: false },
  };
  const apOptions: BarChartOptions = {
    ...base,
    title: 'Average precision per damage class (VehiDE test split)',
    axes: {
      left: { mapsTo: 'value', title: 'Average precision', domain: [0, 1] },
      bottom: { mapsTo: 'key', scaleType: ScaleTypes.LABELS, title: 'Damage class', truncation: noTruncate },
    },
  };
  const modelOptions: BarChartOptions = {
    ...base,
    title: 'Detector comparison (VehiDE test split)',
    axes: {
      left: { mapsTo: 'value', title: 'mAP', domain: [0, 0.6] },
      bottom: { mapsTo: 'key', scaleType: ScaleTypes.LABELS, title: 'Model', truncation: noTruncate },
    },
  };

  return (
    <>
      <div className="vc-spread">
        <PageHeading headingRef={headingRef}>Evaluation</PageHeading>
        <DemoDataTag />
      </div>
      <p className="vc-lead">
        Numbers from <code>results/metrics.json</code> (python -m vericlaim evaluate), the VehiDE detector runs and the
        optional writer measurement. Nothing on this page is computed in the browser.
      </p>

      <div className="vc-kpis">
        <Kpi value={syn ? `${syn.passed}/${syn.total}` : '-'} label="Dev synthetic claims passed" />
        <Kpi value={`${pct(old?.all_fields_match)} → ${pct(v1.all_fields_match)}`} label="Hidden set v1: before → after" note={`n = ${v1.n}`} />
        <Kpi value={pct(v2.all_fields_match)} label="Hidden set v2 (held out)" note={`n = ${v2.n}, all fields match`} />
        <Kpi value={pct(v2.invalid_citation_rate)} label="Invalid citations (v2)" />
        <Kpi value={pct(v2.citation_support_rate)} label="Citations support the decision (v2)" />
        <Kpi value={`${Math.round(pert.n * pert.pass_rate)}/${pert.n}`} label="Perturbation tests passed" />
        <Kpi value={`${ops.latency_ms.mean.toFixed(1)} ms`} label="Mean latency per claim" note={`p95 ${ops.latency_ms.p95.toFixed(1)} ms, rules only`} />
        <Kpi
          value={m.vision_latency ? `${m.vision_latency.mean_ms.toFixed(0)} ms` : '-'}
          label="Image model per photo (CPU)"
          note={m.vision_latency ? `p95 ${m.vision_latency.p95_ms.toFixed(0)} ms` : undefined}
        />
        <Kpi value={`${ops.cost.api_cost_eur_per_claim} EUR`} label="API cost per claim" note="Everything runs locally" />
      </div>

      <Grid narrow>
        <Column sm={4} md={8} lg={8}>
          <ChartCard title="Route confusion matrix" description="Expected route (rows) against the route the pipeline chose (columns), hidden set v2.">
            <HeatmapChart data={confusion} options={heatOptions} />
            <DataView
              caption="Route confusion, hidden set v2"
              columns={['Expected \\ predicted', ...ROUTES.map((r) => ROUTE_NAMES[r])]}
              rows={ROUTES.map((e) => [ROUTE_NAMES[e], ...ROUTES.map((g) => v2.route_confusion?.[e]?.[g] ?? 0)])}
            />
          </ChartCard>
        </Column>
        <Column sm={4} md={8} lg={8}>
          <ChartCard title="Fraud score histogram" description="Scores of the hidden v2 claims, split by expected route, with the medium (0.25) and high (0.50) thresholds.">
            <HistogramChart data={histData} options={histOptions} />
            <DataView caption="Fraud score bins" columns={['Score bin', 'Expected: other routes', 'Expected: fraud review']} rows={binCounts} />
          </ChartCard>
        </Column>
        <Column sm={4} md={8} lg={8}>
          <ChartCard
            title="Latency per step"
            description={`Mean over ${ops.n} evaluation runs. The image step is short here because the evaluation claims carry SVG illustrations, not photos.`}
          >
            <SimpleBarChart data={latencyData} options={latencyOptions} />
            <DataView
              caption="Latency per step"
              columns={['Step', 'Mean (ms)', 'p95 (ms)', 'Runs']}
              rows={perStep.map(([n, s]) => [n, s.mean.toFixed(3), s.p95.toFixed(2), s.n])}
            />
          </ChartCard>
        </Column>
        <Column sm={4} md={8} lg={8}>
          <ChartCard
            title="Per-class average precision"
            description={`Shipped detector (YOLO11s at 640 px) on the VehiDE test split: mAP50 ${m.vision?.mAP50 ?? '-'}, mAP50-95 ${m.vision?.mAP50_95 ?? '-'}.`}
          >
            <GroupedBarChart data={apData} options={apOptions} />
            <DataView
              caption="Per-class average precision"
              columns={['Class', 'AP50', 'AP50-95']}
              rows={perClass.map(([c, s]) => [c.replace('_', ' '), s.ap50.toFixed(3), s.ap50_95.toFixed(3)])}
            />
          </ChartCard>
        </Column>
        <Column sm={4} md={8} lg={16}>
          <ChartCard
            title="Detector comparison"
            description="Test-split metrics (VehiDE test half, never used for training or model choice). A model appears in the chart once its test numbers are computed."
          >
            {modelData.length > 0 && <GroupedBarChart data={modelData} options={modelOptions} />}
            <ul className="vc-model-status" aria-label="Detector status">
              {models.map((x) => (
                <li key={x.run}>
                  <strong>{x.label}</strong>
                  {x.shipped && (
                    <Tag size="sm" type="blue">
                      Shipped
                    </Tag>
                  )}
                  {training(x) ? (
                    <Tag size="sm" type="warm-gray">
                      Training in progress
                    </Tag>
                  ) : !x.test ? (
                    <Tag size="sm" type="cool-gray">
                      Test numbers pending
                    </Tag>
                  ) : null}
                </li>
              ))}
            </ul>
            <DataView
              caption="Detector comparison, VehiDE test split"
              columns={['Model', 'Status', 'Test mAP50', 'Test mAP50-95', 'Test precision', 'Test recall', 'Shipped']}
              rows={models.map((x) => [
                x.label,
                modelStatus(x),
                testCell(x, 'mAP50'),
                testCell(x, 'mAP50_95'),
                testCell(x, 'precision'),
                testCell(x, 'recall'),
                x.shipped ? 'yes' : 'no',
              ])}
            />
          </ChartCard>
        </Column>
      </Grid>

      {Array.isArray(m.limits) && (
        <section className="vc-card" aria-labelledby="limits-title">
          <h2 className="vc-subtitle" id="limits-title">
            Limits of these numbers
          </h2>
          <ul className="vc-list">
            {m.limits.map((l: string) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
