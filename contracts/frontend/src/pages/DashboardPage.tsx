/** Tableau de bord : KPIs, graphiques Recharts, derniers dossiers, état des modèles. */
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  BadgeCheck,
  Bot,
  ClipboardList,
  Clock,
  Cpu,
  FileWarning,
  Gauge,
  Quote,
  ScanSearch,
  ShieldCheck,
  Timer,
  TriangleAlert,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api, ApiError } from '../api';
import type { ClaimOut, HealthResponse, Stats } from '../types';
import { PageLoader } from '../components/Spinner';
import { StatCard } from '../components/StatCard';
import { Badge } from '../components/Badge';
import { DecisionBadge, FraudScoreBadge } from '../components/DecisionBadge';
import { EmptyState } from '../components/EmptyState';
import { fmtDateTime, fmtMs, fmtPercent, statusLabel } from '../utils';
import { useToast } from '../components/Toast';

const DECISION_COLORS: Record<string, string> = {
  COVERED: '#10b981',
  NOT_COVERED: '#f43f5e',
  HUMAN_REVIEW: '#f59e0b',
};

const DECISION_FR: Record<string, string> = {
  COVERED: 'Couvert',
  NOT_COVERED: 'Non couvert',
  HUMAN_REVIEW: 'Revue humaine',
};

const STATUS_COLORS: Record<string, string> = {
  received: '#64748b',
  processing: '#818cf8',
  decided: '#38bdf8',
  failed: '#f43f5e',
  needs_human_review: '#f59e0b',
  closed: '#475569',
};

const CHART_GRID = '#1e293b';
const AXIS = '#64748b';

const tooltipStyle = {
  backgroundColor: '#0f172a',
  border: '1px solid #334155',
  borderRadius: '8px',
  fontSize: '12px',
  color: '#e2e8f0',
};

export default function DashboardPage() {
  const toast = useToast();
  const [stats, setStats] = useState<Stats | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [recent, setRecent] = useState<ClaimOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    Promise.all([api.getStats(), api.getHealth(), api.listClaims({ page: 1, page_size: 5 })])
      .then(([s, h, r]) => {
        if (cancelled) return;
        setStats(s);
        setHealth(h);
        setRecent(r.items);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        const message = err instanceof ApiError ? err.message : 'Erreur inconnue';
        setError(message);
        toast.push(`Impossible de charger le tableau de bord : ${message}`, 'error');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (loading) return <PageLoader label="Chargement des indicateurs…" />;

  if (error || !stats) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Tableau de bord indisponible"
        description={error ?? 'Les données n’ont pas pu être récupérées depuis le backend.'}
        action={
          <button type="button" className="btn-primary" onClick={() => window.location.reload()}>
            Réessayer
          </button>
        }
      />
    );
  }

  const decisionData = Object.entries(stats.by_decision).map(([name, value]) => ({
    name: DECISION_FR[name] ?? name,
    code: name,
    value,
  }));
  const statusData = Object.entries(stats.by_status).map(([name, value]) => ({
    name: statusLabel(name),
    code: name,
    value,
  }));

  return (
    <div className="space-y-6">
      {/* En-tête */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Tableau de bord</h1>
          <p className="mt-1 text-sm text-slate-400">
            Vue d’ensemble du tri et de l’arbitrage des sinistres automobiles.
          </p>
        </div>
        {health && (
          <div className="flex flex-wrap items-center gap-2" title={`Version ${health.version}`}>
            <Badge color={health.status === 'ok' ? 'emerald' : 'rose'}>
              <span
                className={`h-1.5 w-1.5 rounded-full ${health.status === 'ok' ? 'bg-emerald-400' : 'bg-rose-400'}`}
              />
              API {health.status === 'ok' ? 'opérationnelle' : 'dégradée'}
            </Badge>
            <Badge color={health.models.fraud ? 'emerald' : 'rose'} title="Modèle de risque de fraude">
              <Cpu className="h-3 w-3" />
              Modèle fraude : {health.models.fraud ? 'chargé' : 'absent'}
            </Badge>
            <Badge color={health.models.damage ? 'emerald' : 'rose'} title="Modèle de détection de dommages">
              <Cpu className="h-3 w-3" />
              Modèle dommages : {health.models.damage ? 'chargé' : 'absent'}
            </Badge>
          </div>
        )}
      </div>

      {/* KPIs */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Dossiers totaux"
          value={stats.total_claims.toLocaleString('fr-FR')}
          icon={ClipboardList}
          accent="indigo"
          sub={`${stats.high_risk_claims} à haut risque (score ≥ 45)`}
        />
        <StatCard
          title="Couverts (COVERED)"
          value={(stats.by_decision['COVERED'] ?? 0).toLocaleString('fr-FR')}
          icon={BadgeCheck}
          accent="emerald"
        />
        <StatCard
          title="Non couverts (NOT_COVERED)"
          value={(stats.by_decision['NOT_COVERED'] ?? 0).toLocaleString('fr-FR')}
          icon={FileWarning}
          accent="rose"
        />
        <StatCard
          title="Revue humaine (HUMAN_REVIEW)"
          value={(stats.by_decision['HUMAN_REVIEW'] ?? 0).toLocaleString('fr-FR')}
          icon={ScanSearch}
          accent="amber"
        />
        <StatCard
          title="Score de fraude moyen"
          value={stats.avg_fraud_score.toFixed(1)}
          icon={Gauge}
          accent="violet"
          sub="échelle 0–100 · seuil de revue : 45"
        />
        <StatCard
          title="Taux de revue humaine"
          value={fmtPercent(stats.human_review_rate)}
          icon={ScanSearch}
          accent="amber"
          sub="part des dossiers arbitrés par un humain"
        />
        <StatCard
          title="Latence moyenne"
          value={fmtMs(stats.avg_processing_ms)}
          icon={Timer}
          accent="sky"
          sub={`p95 : ${fmtMs(stats.p95_processing_ms)}`}
        />
        <StatCard
          title="Validité des citations"
          value={fmtPercent(stats.citation_validity_rate, 0)}
          icon={Quote}
          accent="emerald"
          sub={`taux automatique : ${fmtPercent(stats.automated_rate)}`}
        />
      </div>

      {/* Graphiques */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <section className="card" aria-label="Répartition par décision">
          <h2 className="mb-4 text-sm font-semibold uppercase tracking-wide text-slate-300">
            Décisions finales
          </h2>
          {decisionData.length === 0 ? (
            <p className="py-12 text-center text-sm text-slate-500">
              Aucune décision enregistrée pour l’instant.
            </p>
          ) : (
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={decisionData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={55}
                    outerRadius={90}
                    paddingAngle={3}
                    strokeWidth={0}
                  >
                    {decisionData.map((entry) => (
                      <Cell key={entry.code} fill={DECISION_COLORS[entry.code] ?? '#64748b'} />
                    ))}
                  </Pie>
                  <Tooltip contentStyle={tooltipStyle} formatter={(v) => [`${v} dossier(s)`, '']} />
                  <Legend iconType="circle" wrapperStyle={{ fontSize: '12px', color: AXIS }} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
        </section>

        <section className="card" aria-label="Répartition par statut">
          <h2 className="mb-4 text-sm font-semibold uppercase tracking-wide text-slate-300">
            Statuts des dossiers
          </h2>
          {statusData.length === 0 ? (
            <p className="py-12 text-center text-sm text-slate-500">Aucun dossier enregistré.</p>
          ) : (
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={statusData} margin={{ top: 8, right: 8, left: -18, bottom: 8 }}>
                  <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="name"
                    tick={{ fill: AXIS, fontSize: 11 }}
                    axisLine={{ stroke: CHART_GRID }}
                    tickLine={false}
                    interval={0}
                    angle={-16}
                    dy={8}
                    height={48}
                  />
                  <YAxis allowDecimals={false} tick={{ fill: AXIS, fontSize: 11 }} axisLine={false} tickLine={false} />
                  <Tooltip
                    cursor={{ fill: 'rgba(99,102,241,0.08)' }}
                    contentStyle={tooltipStyle}
                    formatter={(v) => [`${v} dossier(s)`, 'Nombre']}
                  />
                  <Bar dataKey="value" radius={[6, 6, 0, 0]} maxBarSize={56}>
                    {statusData.map((entry) => (
                      <Cell key={entry.code} fill={STATUS_COLORS[entry.code] ?? '#64748b'} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </section>
      </div>

      {/* Derniers dossiers */}
      <section className="card" aria-label="Derniers dossiers">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-300">
            Derniers dossiers
          </h2>
          <Link
            to="/claims"
            className="text-sm font-medium text-indigo-400 transition hover:text-indigo-300"
          >
            Voir tous les dossiers →
          </Link>
        </div>
        {recent.length === 0 ? (
          <EmptyState
            icon={ClipboardList}
            title="Aucun dossier pour le moment"
            description="Créez un dossier ou chargez le dossier de démonstration depuis « Nouveau dossier »."
            action={
              <Link to="/claims/new" className="btn-primary">
                Créer un dossier
              </Link>
            }
          />
        ) : (
          <ul className="divide-y divide-slate-800">
            {recent.map((c) => (
              <li key={c.claim_id}>
                <Link
                  to={`/claims/${encodeURIComponent(c.claim_id)}`}
                  className="flex flex-wrap items-center gap-3 rounded-lg px-2 py-3 transition hover:bg-slate-800/50"
                >
                  <span className="font-mono text-sm font-medium text-indigo-300">{c.claim_id}</span>
                  <DecisionBadge decision={c.decision} />
                  <FraudScoreBadge score={c.fraud_score} />
                  <span className="ml-auto flex items-center gap-2 text-xs text-slate-500">
                    <Activity className="h-3.5 w-3.5" />
                    {statusLabel(c.status)}
                    <span aria-hidden>·</span>
                    <Clock className="h-3.5 w-3.5" />
                    {fmtDateTime(c.created_at)}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Rappel pédagogique */}
      <div className="flex items-start gap-3 rounded-xl border border-slate-800 bg-slate-900/40 px-4 py-3 text-sm text-slate-400">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-indigo-400" />
        <p>
          <span className="font-medium text-slate-200">Rappel :</span> un score de risque n’est jamais
          une preuve de fraude. Tout dossier avec un score ≥ 45 est routé en revue humaine (clause
          C-04) ; chaque décision cite les preuves qui la soutiennent.
        </p>
        <Bot className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" aria-hidden />
      </div>
    </div>
  );
}
