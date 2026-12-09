/** Jauge circulaire SVG du score de risque de fraude (0-100), seuil 45 marqué — couleurs par thème. */
import { useChartTheme } from '../theme';
import { useI18n } from '../i18n';
import { fraudScoreHex } from '../utils';

export function FraudGauge({
  score,
  size = 88,
  strokeWidth = 8,
  label,
  showThreshold = true,
}: {
  score: number | null | undefined;
  size?: number;
  strokeWidth?: number;
  label?: string;
  showThreshold?: boolean;
}) {
  const chart = useChartTheme();
  const { t } = useI18n();
  const gaugeLabel = label === undefined ? t('detail.gaugeLabel') : label;
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const value = score === null || score === undefined ? 0 : Math.max(0, Math.min(100, score));
  const color = fraudScoreHex(score);
  const progress = (value / 100) * circumference;

  // Position du seuil de revue humaine (45) sur le cercle
  const thresholdAngle = 2 * Math.PI * 0.45 - Math.PI / 2;
  const tx = size / 2 + (radius + strokeWidth / 2 + 3) * Math.cos(thresholdAngle);
  const ty = size / 2 + (radius + strokeWidth / 2 + 3) * Math.sin(thresholdAngle);

  return (
    <div
      className="flex flex-col items-center gap-1"
      title={t('detail.fraudScoreTip', { s: score !== null && score !== undefined ? String(score) : '—' })}
    >
      <div className="relative" style={{ width: size, height: size }}>
        <svg width={size} height={size} className="-rotate-90">
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke={chart.track}
            strokeWidth={strokeWidth}
          />
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke={color}
            strokeWidth={strokeWidth}
            strokeLinecap="round"
            strokeDasharray={`${progress} ${circumference - progress}`}
          />
        </svg>
        {showThreshold && (
          <svg width={size} height={size} className="absolute inset-0">
            <circle cx={tx} cy={ty} r="2.4" fill={chart.marker} />
          </svg>
        )}
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-lg font-bold tabular-nums" style={{ color }}>
            {score === null || score === undefined ? '—' : value.toFixed(0)}
          </span>
          <span className="text-[10px] text-slate-500">/100</span>
        </div>
      </div>
      {gaugeLabel && (
        <span className="text-center text-[11px] leading-tight text-slate-400">{gaugeLabel}</span>
      )}
    </div>
  );
}
