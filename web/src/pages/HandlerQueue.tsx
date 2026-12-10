import {
  ContentSwitcher,
  DataTable,
  Link,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableHeader,
  TableRow,
  TableToolbar,
  TableToolbarContent,
  TableToolbarSearch,
  Tag,
} from '@carbon/react';
import { useMemo, useState } from 'react';
import { DemoDataTag, ErrorBlock, LoadingBlock, PageHeading } from '../components/common';
import { eur, humanDate, sentence } from '../format';
import { useFetch, useFocusHeading } from '../hooks';
import { href } from '../router';
import type { QueueRow, Route } from '../types';

type Filter = 'all' | Route;
const FILTERS: { id: Filter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'automatic', label: 'Automatic' },
  { id: 'human_review', label: 'Human review' },
  { id: 'fraud_review', label: 'Fraud review' },
];

export const ROUTE_TAG: Record<Route, { text: string; type: 'cool-gray' | 'blue' | 'red' }> = {
  automatic: { text: 'Automatic', type: 'cool-gray' },
  human_review: { text: 'Human review', type: 'blue' },
  // Red is reserved for this one danger state, and only in the handler workspace.
  fraud_review: { text: 'Fraud review', type: 'red' },
};

export const DECISION_TEXT: Record<string, string> = {
  covered: 'Covered',
  not_covered: 'Not covered',
  undetermined: 'No decision yet',
};

export function StatusTag({ row }: { row: Pick<QueueRow, 'current' | 'needs_human_decision'> }) {
  if (row.current.by === 'handler') {
    const text =
      row.current.route === 'documents_requested' ? 'Documents requested' : `Handler: ${DECISION_TEXT[row.current.decision]}`;
    return (
      <Tag type="teal" size="sm">
        {text}
      </Tag>
    );
  }
  if (row.needs_human_decision)
    return (
      <Tag type="purple" size="sm">
        Awaiting human decision
      </Tag>
    );
  return (
    <Tag type="green" size="sm">
      Decided automatically
    </Tag>
  );
}

const HEADERS = [
  { key: 'claim_ref', header: 'Claim', sortable: false },
  { key: 'incident_date', header: 'Incident date', sortable: true },
  { key: 'incident_kind', header: 'What happened', sortable: false },
  { key: 'declared_amount_eur', header: 'Amount claimed', sortable: true },
  { key: 'route', header: 'Route', sortable: false },
  { key: 'decision', header: 'System decision', sortable: false },
  { key: 'status', header: 'Status', sortable: false },
];
const LABEL = Object.fromEntries(HEADERS.map((h) => [h.key, h.header])) as Record<string, string>;

export default function HandlerQueue() {
  const queue = useFetch<QueueRow[]>('/api/claims/queue');
  const [filter, setFilter] = useState<Filter>('all');
  const headingRef = useFocusHeading(null);

  const all = queue.data ?? [];
  const awaiting = all.filter((r) => r.needs_human_decision).length;
  const counts = useMemo(() => {
    const c: Record<string, number> = { all: all.length };
    for (const r of all) c[r.route] = (c[r.route] ?? 0) + 1;
    return c;
  }, [all]);
  const byRef = useMemo(() => new Map(all.map((r) => [r.claim_ref, r])), [all]);

  const rows = all
    .filter((r) => filter === 'all' || r.route === filter)
    .map((r) => ({
      id: r.claim_ref,
      claim_ref: r.claim_ref,
      incident_date: r.incident_date ?? '',
      incident_kind: r.title?.en ?? sentence(r.incident_kind),
      declared_amount_eur: r.declared_amount_eur ?? 0,
      route: ROUTE_TAG[r.route].text,
      decision: DECISION_TEXT[r.decision],
      status: r.current.by === 'handler' ? 'Handler' : r.needs_human_decision ? 'Awaiting human decision' : 'Automatic',
    }));

  return (
    <>
      <div className="vc-spread">
        <PageHeading headingRef={headingRef}>Claims queue</PageHeading>
        <DemoDataTag />
      </div>
      <p className="vc-lead">
        Every claim the system has checked. Claims that need a person are never rejected automatically: you make the
        decision.
      </p>

      {queue.loading && <LoadingBlock label="Checking every claim (the first load runs the pipeline once per claim)..." />}
      {queue.error && <ErrorBlock message={queue.error} title="The queue could not be loaded" />}

      {queue.data && (
        <>
          <div className="vc-kpis" style={{ marginBottom: '1.5rem' }}>
            <div className="vc-kpi" role="status">
              <div className="vc-kpi__value">{awaiting}</div>
              <div className="vc-kpi__label">Awaiting human decision</div>
            </div>
            <div className="vc-kpi">
              <div className="vc-kpi__value">{counts.automatic ?? 0}</div>
              <div className="vc-kpi__label">Decided automatically</div>
            </div>
            <div className="vc-kpi">
              <div className="vc-kpi__value">{all.length}</div>
              <div className="vc-kpi__label">Claims in the queue</div>
            </div>
          </div>

          <div style={{ maxWidth: '40rem', marginBottom: '1rem' }}>
            <span className="vc-helper" id="filter-label">
              Filter by route
            </span>
            <ContentSwitcher
              aria-labelledby="filter-label"
              size="md"
              selectedIndex={FILTERS.findIndex((f) => f.id === filter)}
              onChange={(e: { index?: number }) => setFilter(FILTERS[e.index ?? 0].id)}
            >
              {FILTERS.map((f) => (
                <Switch key={f.id} name={f.id} text={`${f.label} (${counts[f.id] ?? 0})`} />
              ))}
            </ContentSwitcher>
          </div>

          <DataTable rows={rows} headers={HEADERS} isSortable>
            {({ rows: tableRows, headers, getTableProps, getHeaderProps, getRowProps, getToolbarProps, onInputChange, getTableContainerProps }) => (
              <TableContainer
                title="Claims"
                description="Sort by incident date or amount. Search by claim, type or status."
                {...getTableContainerProps()}
              >
                <TableToolbar {...getToolbarProps()} aria-label="Claims table toolbar">
                  <TableToolbarContent>
                    <TableToolbarSearch
                      persistent
                      labelText="Search claims"
                      placeholder="Search claims"
                      onChange={(e) => onInputChange(e as React.ChangeEvent<HTMLInputElement>)}
                    />
                  </TableToolbarContent>
                </TableToolbar>
                <Table {...getTableProps()} aria-label="Claims queue" size="md" className="vc-stack-table">
                  <TableHead>
                    <TableRow>
                      {headers.map((h) => {
                        const { key, ...props } = getHeaderProps({
                          header: h,
                          isSortable: HEADERS.find((x) => x.key === h.key)?.sortable,
                        });
                        return (
                          <TableHeader key={key} {...props}>
                            {h.header}
                          </TableHeader>
                        );
                      })}
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {tableRows.map((row) => {
                      const r = byRef.get(row.id)!;
                      const { key, ...rowProps } = getRowProps({ row });
                      return (
                        <TableRow key={key} {...rowProps}>
                          <TableCell data-label={LABEL.claim_ref}>
                            <Link href={href('handler', 'claim', r.claim_ref)}>{r.claim_ref}</Link>
                          </TableCell>
                          <TableCell data-label={LABEL.incident_date}>{humanDate(r.incident_date)}</TableCell>
                          <TableCell data-label={LABEL.incident_kind}>{r.title?.en ?? sentence(r.incident_kind)}</TableCell>
                          <TableCell data-label={LABEL.declared_amount_eur}>{eur(r.declared_amount_eur)}</TableCell>
                          <TableCell data-label={LABEL.route}>
                            <Tag type={ROUTE_TAG[r.route].type} size="sm">
                              {ROUTE_TAG[r.route].text}
                            </Tag>
                          </TableCell>
                          <TableCell data-label={LABEL.decision}>{DECISION_TEXT[r.decision]}</TableCell>
                          <TableCell data-label={LABEL.status}>
                            <StatusTag row={r} />
                          </TableCell>
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              </TableContainer>
            )}
          </DataTable>
          {rows.length === 0 && <p className="vc-helper" style={{ marginTop: '1rem' }}>No claim matches this filter.</p>}
        </>
      )}
    </>
  );
}
