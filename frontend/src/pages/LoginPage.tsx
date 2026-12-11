import { useState, type FormEvent } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { KeyRound, Loader2, LogIn, Moon, ShieldCheck, Sun, UserRound } from 'lucide-react';
import { useAuth } from '../auth';
import { ApiError } from '../api';
import { useI18n } from '../i18n';
import { useTheme } from '../theme';
import { useToast } from '../components/Toast';

const DEMO_ACCOUNTS = [
  { username: 'admin', password: 'admin-vericlaim', role: 'admin', labelKey: 'role.admin', descKey: 'login.demoAdminDesc' },
  { username: 'ajusteur', password: 'ajusteur-vericlaim', role: 'adjuster', labelKey: 'role.adjuster', descKey: 'login.demoAdjusterDesc' },
] as const;

export default function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const toast = useToast();
  const { t, lang, setLang } = useI18n();
  const { isDark, toggleTheme } = useTheme();

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const from = (location.state as { from?: string } | null)?.from ?? '/';

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    setError(null);
    setSubmitting(true);
    try {
      const user = await login(username.trim(), password);
      toast.push(t('login.welcome', { name: user.display_name }), 'success');
      navigate(from, { replace: true });
    } catch (err) {
      const message = err instanceof ApiError ? err.message : t('login.error');
      setError(message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="relative flex min-h-screen items-center justify-center bg-slate-950 px-4 py-10 overflow-hidden">
      <div className="absolute top-0 left-1/2 -translate-x-1/2 w-[800px] h-[500px] bg-indigo-600/10 rounded-full blur-3xl pointer-events-none" />
      <div className="absolute bottom-0 right-0 w-[600px] h-[600px] bg-blue-600/5 rounded-full blur-3xl pointer-events-none" />

      <div className="absolute top-6 end-6 z-10 flex items-center gap-3">
        <div className="flex rounded-xl border border-slate-800 bg-slate-900/80 p-1" role="group" aria-label={t('common.langToggle')}>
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
        <button
          type="button"
          onClick={toggleTheme}
          className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-slate-800 bg-slate-900/80 text-slate-400 transition-all duration-200 hover:border-slate-700 hover:bg-slate-800 hover:text-slate-200"
          title={t('common.themeToggle')}
          aria-label={t('common.themeToggle')}
        >
          {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </button>
      </div>

      <div className="relative w-full max-w-md">
        <div className="rounded-2xl border border-slate-800 bg-slate-900/90 p-8 shadow-2xl shadow-black/50">
          <div className="mb-8 flex flex-col items-center text-center">
            <div className="mb-5 flex h-16 w-16 items-center justify-center rounded-2xl bg-indigo-600 shadow-lg shadow-indigo-600/20 ring-1 ring-white/10">
              <ShieldCheck className="h-8 w-8 text-white" />
            </div>
            <h1 className="text-3xl font-bold tracking-tight ">
              VeriClaim
            </h1>
            <p className="mt-2 text-sm font-medium leading-relaxed text-slate-400">
              {t('login.subtitle')}
            </p>
          </div>

          <div className="mb-6 rounded-xl border border-slate-800 bg-slate-950/50 p-4">
            <p className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-500">
              {t('login.demo')}
            </p>
            <div className="space-y-2.5">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.username}
                  type="button"
                  onClick={() => {
                    setUsername(acc.username);
                    setPassword(acc.password);
                    setError(null);
                  }}
                  className="w-full rounded-xl border border-slate-800 bg-slate-900 px-4 py-3 text-start transition-all duration-200 hover:border-indigo-500/40 hover:bg-indigo-500/5"
                  title={t('login.fill', { u: acc.username })}
                >
                  <div className="flex items-center justify-between gap-3">
                    <span className="text-sm font-semibold text-slate-200">{t(acc.labelKey)}</span>
                    <code className="rounded-lg bg-slate-800 px-2 py-1 text-[11px] font-medium text-indigo-300 ring-1 ring-inset ring-slate-700">
                      {acc.username} / {acc.password}
                    </code>
                  </div>
                  <p className="mt-1.5 text-xs font-medium text-slate-500">{t(acc.descKey)}</p>
                </button>
              ))}
            </div>
          </div>

          <form onSubmit={handleSubmit} className="space-y-5" noValidate>
            <div>
              <label htmlFor="username" className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-400">
                {t('login.username')}
              </label>
              <div className="relative">
                <UserRound className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
                <input
                  id="username"
                  name="username"
                  type="text"
                  autoComplete="username"
                  required
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder={t('login.usernamePh')}
                  className="w-full rounded-xl border border-slate-700 bg-slate-950 px-9 py-3 text-sm text-slate-200 placeholder-slate-500 outline-none transition-all duration-200 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
                />
              </div>
            </div>
            <div>
              <label htmlFor="password" className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-400">
                {t('login.password')}
              </label>
              <div className="relative">
                <KeyRound className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
                <input
                  id="password"
                  name="password"
                  type="password"
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={t('login.passwordPh')}
                  className="w-full rounded-xl border border-slate-700 bg-slate-950 px-9 py-3 text-sm text-slate-200 placeholder-slate-500 outline-none transition-all duration-200 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
                />
              </div>
            </div>

            {error && (
              <div
                role="alert"
                className="flex items-center gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm font-medium text-rose-300"
              >
                <svg className="h-4 w-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                </svg>
                {error}
              </div>
            )}

            <button 
              type="submit" 
              disabled={submitting} 
              className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-500/20 transition-all duration-200 hover:bg-indigo-500 hover:scale-[1.02] active:scale-[0.98] disabled:opacity-70 disabled:hover:scale-100"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                  {t('login.submitting')}
                </>
              ) : (
                <>
                  <LogIn className="h-4 w-4" aria-hidden />
                  {t('login.submit')}
                </>
              )}
            </button>
          </form>
        </div>

        <p className="mt-8 text-center text-xs font-medium text-slate-600">
          {t('login.footer')}
        </p>
      </div>
    </div>
  );
}