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
} from '@carbon/react';
import { DemoDataTag, ErrorBlock, LoadingBlock, PageHeading, ScrollBox } from '../components/common';
import { useFetch, useFocusHeading, usePhone } from '../hooks';

/* eslint-disable @typescript-eslint/no-explicit-any */
type Any = any;

interface MetricsResponse {
  metrics: Any;
  model_comparison: Any;
  vision_test: Any;
  llm_writer: Any;
  synthetic: Any;
  audio: Any;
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
        <ScrollBox label={caption}>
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
        </ScrollBox>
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

/** "small · CPU int8" / "medium · GPU float16". */
const configLabel = (x: Any) => `${x.model} · ${x.device === 'cuda' ? 'GPU' : 'CPU'} ${x.compute_type}`;

/** Speech-to-text on the four synthetic clips (results/audio/metrics.json, eval/audio_eval.py). */
function VoiceCard({ audio }: { audio: Any }) {
  const models: Any[] = audio.models ?? [];
  const shipped = models.find((x) => x.model === audio.shipped_model && x.device === 'cpu') ?? models[0];
  if (!shipped) return null;
  const others = models.filter((x) => x !== shipped);
  const n = shipped.clips.length;
  return (
    <ChartCard
      title="Voice"
      description={`Speech-to-text (faster-whisper) on ${n} synthetic clips, three configurations: ${models.map(configLabel).join(', ')}. Each clip is attached to the PHO-001 claim and the voice/form check runs as in the app. The app picks medium on a GPU when one is usable, small on CPU otherwise.`}
    >
      <div className="vc-kpis">
        <Kpi value={shipped.mean_wer.toFixed(2)} label={`Mean word error rate, ${configLabel(shipped)}`} note={others.map((o) => `${configLabel(o)}: ${o.mean_wer.toFixed(2)}`).join(' · ')} />
        <Kpi value={`${shipped.mean_transcribe_s.toFixed(1)} s`} label={`Transcription per clip, ${configLabel(shipped)}`} note={others.map((o) => `${configLabel(o)}: ${o.mean_transcribe_s.toFixed(1)} s`).join(' · ')} />
        <Kpi value={`${shipped.detected_as_expected} of ${n}`} label="Clips with exactly the expected voice/form differences" note={others.map((o) => `${configLabel(o)}: ${o.detected_as_expected} of ${n}`).join(' · ')} />
        <Kpi value={models.some((x) => x.any_fraud_route) ? 'yes' : 'none'} label="Clips sent to fraud review" note="Differences only ask for a human check" />
      </div>
      <p className="vc-helper" style={{ marginTop: '1rem' }}>
        {audio.note}
      </p>
      <DataView
        caption="Voice evaluation per clip and configuration"
        columns={['Clip', 'Case', 'Configuration', 'WER', 'Seconds', 'Flagged', 'Unclear (not compared)', 'Expected', 'Route']}
        rows={shipped.clips.flatMap((c: Any, i: number) =>
          models.map((x) => {
            const r = x.clips[i];
            return [
              `${c.clip} (${c.lang})`,
              c.case,
              configLabel(x),
              r.wer.toFixed(2),
              r.transcribe_s_mean.toFixed(1),
              r.flagged_mismatches.join(', ') || 'none',
              (r.unclear ?? []).join(', ') || 'none',
              c.expected_mismatches.join(', ') || 'none',
              ROUTE_NAMES[r.route] ?? r.route,
            ];
          }),
        )}
      />
    </ChartCard>
  );
}

export default function Evaluation() {
  const res = useFetch<MetricsResponse>('/api/metrics');
  const headingRef = useFocusHeading(null);
  // Phones: legends under the chart, a little less height.
  const phone = usePhone();
  const chartBase = phone ? { ...base, height: '300px', legend: { ...base.legend, position: 'bottom' as Any } } : base;
  // On phones the card heading above names the chart; Carbon would cut its own title at this width.
  const chartTitle = (t: string) => (phone ? undefined : t);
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

  // Detector comparison: three models on the same VehiDE test split (results/vision/model_comparison.json).
  const cmp: Any = res.data?.model_comparison ?? {};
  const models: Any[] = (cmp.models ?? []).filter((x: Any) => x.test);
  const classes: string[] = Object.keys(models[0]?.test?.per_class_mAP50 ?? {});
  const accuracyData = models.flatMap((x) => [
    { group: x.label, key: 'Overall', value: x.test.mAP50 },
    ...classes.map((c) => ({ group: x.label, key: c.replace('_', ' '), value: x.test.per_class_mAP50[c] })),
  ]);
  const cpuData = models.flatMap((x) =>
    x.latency
      ? [
          { group: 'Mean', key: x.label, value: x.latency.cpu_mean_s },
          { group: 'p95', key: x.label, value: x.latency.cpu_p95_s },
        ]
      : [],
  );
  const shipped = models.find((x) => x.shipped);
  const others = models.filter((x) => !x.shipped && x.latency);
  const f3 = (v: number) => v.toFixed(3);

  const heatOptions: HeatmapChartOptions = {
    ...chartBase,
    title: chartTitle('Route confusion, hidden set v2'),
    axes: {
      bottom: { title: 'Predicted route', mapsTo: 'key', scaleType: ScaleTypes.LABELS },
      left: { title: 'Expected route', mapsTo: 'group', scaleType: ScaleTypes.LABELS },
    },
    heatmap: { colorLegend: { title: 'Claims' } },
  };
  const histOptions: HistogramChartOptions = {
    ...chartBase,
    title: chartTitle('Fraud score distribution, hidden set v2'),
    axes: {
      bottom: { title: 'Fraud risk score', mapsTo: 'value', bins: Array.from({ length: 21 }, (_, i) => i / 20), limitDomainToBins: true, thresholds },
      left: { title: 'Claims', scaleType: ScaleTypes.LINEAR, stacked: true, binned: true },
    },
  };
  const latencyOptions: BarChartOptions = {
    ...chartBase,
    height: '420px',
    title: chartTitle('Mean latency per pipeline step (ms)'),
    axes: {
      left: { mapsTo: 'key', scaleType: ScaleTypes.LABELS, title: 'Step' },
      bottom: { mapsTo: 'value', title: 'Milliseconds (mean)' },
    },
    legend: { enabled: false },
  };
  const apOptions: BarChartOptions = {
    ...chartBase,
    title: chartTitle('Average precision per damage class (VehiDE test split)'),
    axes: {
      left: { mapsTo: 'value', title: 'Average precision', domain: [0, 1] },
      bottom: { mapsTo: 'key', scaleType: ScaleTypes.LABELS, title: 'Damage class', truncation: noTruncate },
    },
  };
  const accuracyOptions: BarChartOptions = {
    ...chartBase,
    height: '360px',
    title: chartTitle('mAP50 per damage class, VehiDE test split'),
    axes: {
      left: { mapsTo: 'value', title: 'mAP50', domain: [0, 1] },
      bottom: { mapsTo: 'key', scaleType: ScaleTypes.LABELS, title: 'Damage class', truncation: noTruncate },
    },
  };
  const cpuOptions: BarChartOptions = {
    ...chartBase,
    height: '360px',
    title: chartTitle('CPU time per photo (seconds)'),
    axes: {
      left: { mapsTo: 'value', title: 'Seconds per photo', domain: [0, 0.6] },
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
          value={shipped?.latency ? `${shipped.latency.cpu_mean_s.toFixed(2)} s` : '-'}
          label="Image model per photo (CPU)"
          note={shipped?.latency ? `p95 ${shipped.latency.cpu_p95_s.toFixed(2)} s, ${shipped.label}, same run as the comparison below` : undefined}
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
            description={`Three detectors on the same ${cmp.test_split ?? 'VehiDE test split'}, never used for training or model choice.`}
          >
            {shipped && others.length === 2 && (
              <p className="vc-decision">
                Decision: we keep {shipped.label}, which is as accurate overall as the 896 px models, the best on large damage
                (missing parts, broken glass) that the severity check relies on, and the fastest on CPU ({f3(shipped.latency.cpu_mean_s)} s
                per photo against {f3(others[0].latency.cpu_mean_s)} s and {f3(others[1].latency.cpu_mean_s)} s), while the 896 px
                input only helps thin damage such as cracks and scratches.
              </p>
            )}
            <Grid narrow>
              <Column sm={4} md={8} lg={10}>
                <GroupedBarChart data={accuracyData} options={accuracyOptions} />
                <DataView
                  caption="Detector accuracy, VehiDE test split"
                  columns={['Measure', ...models.map((x) => x.label + (x.shipped ? ' (shipped)' : ''))]}
                  rows={[
                    ['mAP50, all classes', ...models.map((x) => f3(x.test.mAP50))],
                    ['mAP50-95, all classes', ...models.map((x) => f3(x.test.mAP50_95))],
                    ['Precision', ...models.map((x) => f3(x.test.precision))],
                    ['Recall', ...models.map((x) => f3(x.test.recall))],
                    ...classes.map((c) => [`mAP50, ${c.replace('_', ' ')}`, ...models.map((x) => f3(x.test.per_class_mAP50[c]))]),
                  ]}
                />
              </Column>
              <Column sm={4} md={8} lg={6}>
                <GroupedBarChart data={cpuData} options={cpuOptions} />
                <DataView
                  caption="Detector speed and size"
                  columns={['Model', 'CPU mean (s)', 'CPU p95 (s)', 'GPU (ms)', 'Size (MB)', 'Shipped']}
                  rows={models.map((x) => [
                    x.label,
                    x.latency ? f3(x.latency.cpu_mean_s) : '-',
                    x.latency ? f3(x.latency.cpu_p95_s) : '-',
                    x.latency?.gpu_ms ?? '-',
                    x.latency?.size_mb ?? '-',
                    x.shipped ? 'yes' : 'no',
                  ])}
                />
              </Column>
            </Grid>
            <p className="vc-helper" style={{ marginTop: '1rem' }}>
              CPU timing: {cmp.latency_protocol ?? '-'} The image-model tile above uses this same run.
            </p>
          </ChartCard>
        </Column>
        {res.data?.audio && (
          <Column sm={4} md={8} lg={16}>
            <VoiceCard audio={res.data.audio} />
          </Column>
        )}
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
