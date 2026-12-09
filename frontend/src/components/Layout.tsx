/**
 * Layout global : sidebar gauche (repliée en icônes sous lg) + barre supérieure
 * (sélecteur de langue, thème, utilisateur, rôle, déconnexion) + contenu routé.
 * RTL : propriétés logiques (ms/me/start/end) → inversion automatique en arabe.
 */
import { useCallback, useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  ClipboardList,
  FilePlus2,
  FlaskConical,
  History,
  Languages,
  LayoutDashboard,
  LogOut,
  Moon,
  ScrollText,
  ShieldCheck,
  Sun,
  UserRound,
} from 'lucide-react';
import { api } from '../api';
import { useAuth } from '../auth';
import { useI18n } from '../i18n';
import { useTheme } from '../theme';

interface NavItem {
  to: string;
  labelKey: string;
  icon: typeof LayoutDashboard;
  end: boolean;
  badge?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { to: '/', labelKey: 'nav.dashboard', icon: LayoutDashboard, end: true },
  { to: '/claims', labelKey: 'nav.claims', icon: ClipboardList, end: false },
  { to: '/claims/new', labelKey: 'nav.newClaim', icon: FilePlus2, end: false },
  { to: '/review', labelKey: 'nav.review', icon: UserRound, end: false, badge: true },
  { to: '/audit', labelKey: 'nav.audit', icon: History, end: false },
  { to: '/evaluation', labelKey: 'nav.evaluation', icon: FlaskConical, end: false },
];

/** Sélecteur de langue FR / العربية */
function LanguageSwitcher() {
  const { lang, setLang, t } = useI18n();
  return (
    <div className="seg-toggle" role="group" aria-label={t('common.langToggle')}>
      <Languages className="mx-1 h-3.5 w-3.5 text-slate-400" aria-hidden />
      <button
        type="button"
        onClick={() => setLang('fr')}
        className={lang === 'fr' ? 'on' : ''}
        aria-pressed={lang === 'fr'}
      >
        FR
      </button>
      <button
        type="button"
        onClick={() => setLang('ar')}
        className={lang === 'ar' ? 'on' : ''}
        aria-pressed={lang === 'ar'}
      >
        العربية
      </button>
    </div>
  );
}

/** Bascule thème clair / sombre */
function ThemeToggle() {
  const { isDark, toggleTheme, t } = useThemePlusI18n();
  return (
    <button
      type="button"
      onClick={toggleTheme}
      className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-700 bg-slate-900 text-slate-400 transition hover:bg-slate-800 hover:text-slate-200"
      title={t('common.themeToggle')}
      aria-label={t('common.themeToggle')}
    >
      {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
    </button>
  );
}

function useThemePlusI18n() {
  const theme = useTheme();
  const { t } = useI18n();
  return { ...theme, t };
}

export function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const { t } = useI18n();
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

  const roleLabel =
    user?.role === 'admin'
      ? t('role.admin')
      : user?.role === 'adjuster'
        ? t('role.adjuster')
        : (user?.role ?? '');

  return (
    <div className="flex min-h-screen bg-slate-950">
      {/* ------------------------------------------------ sidebar */}
      <aside className="sticky top-0 flex h-screen w-16 shrink-0 flex-col border-e border-slate-800 bg-slate-900/70 lg:w-64">
        <div className="flex items-center gap-3 px-3 py-5 lg:px-5">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-indigo-600 shadow-lg shadow-indigo-950/40">
            <ShieldCheck className="h-5 w-5 text-white" />
          </div>
          <div className="hidden lg:block">
            <p className="text-base font-semibold tracking-tight text-slate-100">VeriClaim</p>
            <p className="text-[11px] uppercase tracking-widest text-slate-500">HackShield E2</p>
          </div>
        </div>

        <nav aria-label={t('nav.main')} className="mt-2 flex-1 space-y-1 px-2 lg:px-3">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                title={t(item.labelKey)}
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
                    <span className="hidden flex-1 lg:inline">{t(item.labelKey)}</span>
                    {item.badge && reviewCount > 0 && (
                      <span
                        className="flex h-5 min-w-5 items-center justify-center rounded-full bg-amber-500 px-1.5 text-[10px] font-bold tabular-nums text-amber-950"
                        aria-label={`${reviewCount} ${t('nav.reviewBadge')}`}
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
              <p className="text-xs text-slate-500">{roleLabel}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleLogout}
            title={t('common.logout')}
            className="mt-1 flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium text-slate-400 transition hover:bg-rose-500/10 hover:text-rose-300"
          >
            <LogOut className="h-5 w-5 shrink-0" />
            <span className="hidden lg:inline">{t('common.logout')}</span>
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
          <div className="hidden text-sm text-slate-400 lg:block">{t('app.tagline')}</div>
          <div className="flex items-center gap-3">
            <div className="hidden text-start sm:block">
              <span className="block text-sm font-medium text-slate-200">{user?.display_name}</span>
              <span className="block text-xs text-slate-500">
                {roleLabel} · @{user?.username}
              </span>
            </div>
            <LanguageSwitcher />
            <ThemeToggle />
            <button
              type="button"
              onClick={handleLogout}
              className="btn-secondary px-3 py-1.5 text-xs"
              aria-label={t('common.logout')}
            >
              <LogOut className="h-4 w-4" />
              <span className="hidden sm:inline">{t('common.logout')}</span>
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
