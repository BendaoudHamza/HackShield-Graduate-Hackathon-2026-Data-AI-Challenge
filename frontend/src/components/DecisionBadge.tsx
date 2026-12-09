/** Badges métier : statut du dossier, décision, routage, score de fraude. */
import { Badge, type BadgeColor } from './Badge';
import {
  decisionLabel,
  fraudScoreColor,
  routeLabel,
  statusLabel,
} from '../utils';

export function StatusBadge({ status }: { status: string }) {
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
    <Badge color={color} title={`Statut : ${status}`}>
      {statusLabel(status)}
    </Badge>
  );
}

export function DecisionBadge({ decision }: { decision: string | null | undefined }) {
  if (!decision) return <Badge color="slate">Non décidé</Badge>;
  const color: BadgeColor =
    decision === 'COVERED'
      ? 'emerald'
      : decision === 'NOT_COVERED'
        ? 'rose'
        : decision === 'HUMAN_REVIEW'
          ? 'amber'
          : 'slate';
  return (
    <Badge color={color} title={`Décision : ${decision}`}>
      {decisionLabel(decision)}
    </Badge>
  );
}

export function RouteBadge({ route }: { route: string | null | undefined }) {
  if (!route) return null;
  const color: BadgeColor =
    route === 'automatic' ? 'violet' : route === 'fraud_review' ? 'rose' : 'amber';
  return (
    <Badge color={color} title={`Routage : ${route}`}>
      {routeLabel(route)}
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
  if (score === null || score === undefined) {
    return <Badge color="slate" title="Score de fraude indisponible">Score n/d</Badge>;
  }
  const color = fraudScoreColor(score);
  const labels: Record<string, string> = {
    emerald: 'Risque faible',
    amber: 'Risque modéré',
    rose: 'Risque élevé',
    slate: 'Indéterminé',
  };
  return (
    <Badge color={color} title={`Score de risque de fraude : ${score}/100`}>
      <span className="font-semibold tabular-nums">{score.toFixed(1)}</span>
      <span className="text-[10px] opacity-80">/100</span>
      {showLabel && <span className="ml-1 hidden sm:inline">{labels[color]}</span>}
    </Badge>
  );
}
