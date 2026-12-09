/** Badges métier : statut du dossier, décision, routage, score de fraude (i18n). */
import { Badge, type BadgeColor } from './Badge';
import { fraudScoreColor } from '../utils';
import { useLabels, useT } from '../i18n';

export function StatusBadge({ status }: { status: string }) {
  const labels = useLabels();
  const t = useT();
  const color: BadgeColor =
    status === 'decided'
      ? 'sky'
      : status === 'needs_human_review'
        ? 'amber'
        : status === 'failed'
          ? 'rose'
          : status === 'processing'
            ? 'indigo'
            : status === 'closed'
              ? 'slate'
              : 'slate';
  return (
    <Badge color={color} title={t('badge.statusTip', { s: status })}>
      {labels.status(status)}
    </Badge>
  );
}

export function DecisionBadge({ decision }: { decision: string | null | undefined }) {
  const labels = useLabels();
  const t = useT();
  if (!decision) return <Badge color="slate">{t('decision.NONE')}</Badge>;
  const color: BadgeColor =
    decision === 'COVERED'
      ? 'emerald'
      : decision === 'NOT_COVERED'
        ? 'rose'
        : decision === 'HUMAN_REVIEW'
          ? 'amber'
          : 'slate';
  return (
    <Badge color={color} title={t('badge.decisionTip', { d: decision })}>
      {labels.decision(decision)}
    </Badge>
  );
}

export function RouteBadge({ route }: { route: string | null | undefined }) {
  const labels = useLabels();
  const t = useT();
  if (!route) return null;
  const color: BadgeColor =
    route === 'automatic' ? 'violet' : route === 'fraud_review' ? 'rose' : 'amber';
  return (
    <Badge color={color} title={t('badge.routeTip', { r: route })}>
      {labels.route(route)}
    </Badge>
  );
}

/** Badge du score de fraude : <30 vert, 30-45 orange, ≥45 rouge. */
export function FraudScoreBadge({
  score,
  showLabel = true,
}: {
  score: number | null | undefined;
  showLabel?: boolean;
}) {
  const labels = useLabels();
  const t = useT();
  if (score === null || score === undefined) {
    return (
      <Badge color="slate" title={t('fraudScore.tipNa')}>
        {t('fraudScore.nd')}
      </Badge>
    );
  }
  const color = fraudScoreColor(score);
  return (
    <Badge color={color} title={t('detail.fraudScoreTip', { s: score.toFixed(1) })}>
      <span dir="ltr" className="font-semibold tabular-nums">
        {score.toFixed(1)}/100
      </span>
      {showLabel && (
        <span className="ms-1 hidden sm:inline">{labels.fraudRisk(color)}</span>
      )}
    </Badge>
  );
}
