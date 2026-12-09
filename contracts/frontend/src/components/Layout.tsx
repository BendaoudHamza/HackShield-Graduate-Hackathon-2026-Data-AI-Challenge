/**
 * Layout global : sidebar gauche (repliée en icônes sous lg) + barre supérieure
 * (utilisateur, rôle, déconnexion) + contenu routé.
 */
import { useCallback, useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  ClipboardList,
  FilePlus2,
  FlaskConical,
  History,
  LayoutDashboard,
  LogOut,
  ScrollText,
  ShieldCheck,
  UserRound,
} from 'lucide-react';
import { api } from '../api';
import { useAuth } from '../auth';

const ROLE_LABELS: Record<string, string> = {
  admin: 'Administrateur',
  adjuster: 'Ajusteur',
};

const NAV_ITEMS = [
  { to: '/', label: 'Tableau de bord', icon: LayoutDashboard, end: true },
  { to: '/claims', label: 'Dossiers', icon: ClipboardList, end: false },
  { to: '/claims/new', label: 'Nouveau dossier', icon: FilePlus2, end: false },
  { to: '/review', label: 'Revue humaine', icon: UserRound, end: false, badge: true },
  { to: '/audit', label: 'Journal d’audit', icon: History, end: false },
  { to: '/evaluation', label: 'Évaluation', icon: FlaskConical, end: false },
];

export function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [reviewCount, setReviewCount] = useState<number>(0);

  const refreshCount = useCallback(() => {
    api
      .getReviewQueue()
      .then((r) => setReviewCount(r.total))
      .catch(() => setReviewCount(0));
  }, []);

  useEffect(() => {
    refreshCount();
    const onRefresh = () => refreshCount();
    window.addEventListener('vericlaim:refresh-count', onRefresh);
    return () => window.removeEventListener('vericlaim:refresh-count', onRefresh);
  }, [refreshCount, location.pathname]);

  const handleLogout = () => {
    logout();
    navigate('/login', { replace: true });
  };

  return (
    <div className="flex min-h-screen bg-slate-950">
      {/* ------------------------------------------------ sidebar */}
      <aside className="sticky top-0 flex h-screen w-16 shrink-0 flex-col border-r border-slate-800 bg-slate-900/70 lg:w-64">
        <div className="flex items-center gap-3 px-3 py-5 lg:px-5">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-indigo-600 shadow-lg shadow-indigo-950">
            <ShieldCheck className="h-5 w-5 text-white" />
          </div>
          <div className="hidden lg:block">
            <p className="text-base font-semibold tracking-tight text-white">VeriClaim</p>
            <p className="text-[10px] uppercase tracking-widest text-slate-500">HackShield E2</p>
          </div>
        </div>

        <nav aria-label="Navigation principale" className="mt-2 flex-1 space-y-1 px-2 lg:px-3">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                title={item.label}
                className={({ isActive }) =>
                  `group flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
                    isActive
                      ? 'bg-indigo-600/15 text-indigo-300 ring-1 ring-inset ring-indigo-500/40'
                      : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-200'
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <Icon
                      className={`h-5 w-5 shrink-0 ${isActive ? 'text-indigo-400' : 'text-slate-500 group-hover:text-slate-300'}`}
                    />
                    <span className="hidden flex-1 lg:inline">{item.label}</span>
                    {item.badge && reviewCount > 0 && (
                      <span
                        className={`flex h-5 min-w-5 items-center justify-center rounded-full px-1.5 text-[10px] font-bold tabular-nums ${
                          isActive ? 'bg-amber-500 text-slate-950' : 'bg-amber-500/90 text-slate-950'
                        }`}
                        aria-label={`${reviewCount} dossiers en attente de revue`}
                      >
                        {reviewCount > 99 ? '99+' : reviewCount}
                      </span>
                    )}
                  </>
                )}
              </NavLink>
            );
          })}
        </nav>

        <div className="border-t border-slate-800 px-2 py-3 lg:px-3">
          <div className="flex items-center gap-3 rounded-lg px-2 py-2">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-slate-800 text-xs font-bold uppercase text-indigo-300">
              {(user?.display_name ?? '?').slice(0, 2)}
            </div>
            <div className="hidden min-w-0 lg:block">
              <p className="truncate text-sm font-medium text-slate-200">{user?.display_name}</p>
              <p className="text-xs text-slate-500">{ROLE_LABELS[user?.role ?? ''] ?? user?.role}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleLogout}
            title="Se déconnecter"
            className="mt-1 flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium text-slate-400 transition hover:bg-rose-500/10 hover:text-rose-300"
          >
            <LogOut className="h-5 w-5 shrink-0" />
            <span className="hidden lg:inline">Déconnexion</span>
          </button>
        </div>
      </aside>

      {/* ------------------------------------------------ contenu */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-40 flex items-center justify-between gap-4 border-b border-slate-800 bg-slate-950/80 px-4 py-3 backdrop-blur lg:px-6">
          <div className="flex items-center gap-2 text-sm text-slate-400 lg:hidden">
            <ScrollText className="h-4 w-4" />
            <span>VeriClaim</span>
          </div>
          <div className="hidden text-sm text-slate-400 lg:block">
            HackShield Graduate Hackathon E2 — Arbitrage de sinistres avec preuves traçables
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden text-right sm:block">
              <span className="block text-sm font-medium text-slate-200">{user?.display_name}</span>
              <span className="block text-xs text-slate-500">
                {ROLE_LABELS[user?.role ?? ''] ?? user?.role} · @{user?.username}
              </span>
            </span>
            <button
              type="button"
              onClick={handleLogout}
              className="btn-secondary px-3 py-1.5 text-xs"
              aria-label="Se déconnecter"
            >
              <LogOut className="h-4 w-4" />
              <span className="hidden sm:inline">Déconnexion</span>
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 lg:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
