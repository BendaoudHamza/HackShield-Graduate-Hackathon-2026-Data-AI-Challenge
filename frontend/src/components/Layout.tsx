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

function LanguageSwitcher() {
  const { lang, setLang, t } = useI18n();
  return (
    <div className="flex items-center rounded-xl border border-slate-800 bg-slate-900/80 p-1" role="group" aria-label={t('common.langToggle')}>
      <Languages className="mx-1.5 h-3.5 w-3.5 text-slate-500" aria-hidden />
      <button
        type="button"
        onClick={() => setLang('fr')}
        className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all duration-200 ${lang === 'fr' ? 'bg-indigo-600 text-white shadow-md' : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800'}`}
        aria-pressed={lang === 'fr'}
      >
        FR
      </button>
      <button
        type="button"
        onClick={() => setLang('ar')}
        className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all duration-200 ${lang === 'ar' ? 'bg-indigo-600 text-white shadow-md' : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800'}`}
        aria-pressed={lang === 'ar'}
      >
        العربية
      </button>
    </div>
  );
}

function ThemeToggle() {
  const { isDark, toggleTheme, t } = useThemePlusI18n();
  return (
    <button
      type="button"
      onClick={toggleTheme}
      className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-slate-800 bg-slate-900/80 text-slate-400 transition-all duration-200 hover:border-slate-700 hover:bg-slate-800 hover:text-slate-200"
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
      <aside className="sticky top-0 flex h-screen w-16 shrink-0 flex-col border-e border-slate-800/60 bg-slate-900/70 backdrop-blur-xl lg:w-64">
        <div className="flex items-center gap-3 px-3 py-5 lg:px-5">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-indigo-700 shadow-lg shadow-indigo-500/20 ring-1 ring-white/10">
            <ShieldCheck className="h-5 w-5 text-white" />
          </div>
          <div className="hidden lg:block">
            <p className="text-base font-bold tracking-tight ">VeriClaim</p>
            <p className="text-[10px] font-semibold uppercase tracking-widest text-slate-500">HackShield E2</p>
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
                  `group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-all duration-200 ${
                    isActive
                      ? 'bg-indigo-500/10 text-indigo-300 ring-1 ring-inset ring-indigo-500/20'
                      : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <Icon
                      className={`h-5 w-5 shrink-0 transition-colors ${isActive ? 'text-indigo-400' : 'text-slate-500 group-hover:text-slate-300'}`}
                    />
                    <span className="hidden flex-1 lg:inline">{t(item.labelKey)}</span>
                    {item.badge && reviewCount > 0 && (
                      <span
                        className="flex h-5 min-w-5 items-center justify-center rounded-full bg-amber-500/10 px-1.5 text-[10px] font-bold tabular-nums text-amber-400 ring-1 ring-inset ring-amber-500/20"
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

        <div className="border-t border-slate-800/60 px-2 py-4 lg:px-3">
          <div className="flex items-center gap-3 rounded-xl bg-slate-950/40 px-3 py-2.5 ring-1 ring-inset ring-slate-800/50">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-indigo-500 to-indigo-700 text-xs font-bold uppercase text-white ring-1 ring-white/10">
              {(user?.display_name ?? '?').slice(0, 2)}
            </div>
            <div className="hidden min-w-0 lg:block">
              <p className="truncate text-sm font-semibold text-slate-200">{user?.display_name}</p>
              <p className="text-xs font-medium text-slate-500">{roleLabel}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleLogout}
            title={t('common.logout')}
            className="mt-2 flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium text-slate-400 transition-all duration-200 hover:bg-rose-500/10 hover:text-rose-300"
          >
            <LogOut className="h-4 w-4 shrink-0" />
            <span className="hidden lg:inline">{t('common.logout')}</span>
          </button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-40 flex items-center justify-between gap-4 border-b border-slate-800/60 bg-slate-950/80 px-4 py-3 backdrop-blur-xl lg:px-6">
          <div className="flex items-center gap-2 text-sm font-medium text-slate-400 lg:hidden">
            <ScrollText className="h-4 w-4" />
            <span>VeriClaim</span>
          </div>
          <div className="hidden text-sm font-medium text-slate-400 lg:block">{t('app.tagline')}</div>
          <div className="flex items-center gap-4">
            <div className="hidden text-end sm:block">
              <span className="block text-sm font-semibold text-slate-200">{user?.display_name}</span>
              <span className="block text-xs font-medium text-slate-500">
                {roleLabel} · @{user?.username}
              </span>
            </div>
            <LanguageSwitcher />
            <ThemeToggle />
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-700/50 bg-slate-800/50 px-3 py-2 text-xs font-semibold text-slate-300 transition-all duration-200 hover:bg-rose-500/10 hover:text-rose-300 hover:border-rose-500/30"
              aria-label={t('common.logout')}
            >
              <LogOut className="h-3.5 w-3.5" />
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