/** Page de connexion : carte centrée moderne + sélecteurs langue/thème + comptes de démonstration. */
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
    <div className="relative flex min-h-screen items-center justify-center bg-gradient-to-br from-slate-950 via-slate-950 to-indigo-950/40 px-4 py-10 dark:from-slate-950 dark:to-indigo-950/30">
      {/* Sélecteurs flottants (langue + thème) */}
      <div className="absolute top-4 end-4 flex items-center gap-2">
        <div className="seg-toggle" role="group" aria-label={t('common.langToggle')}>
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
        <button
          type="button"
          onClick={toggleTheme}
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-700 bg-slate-900 text-slate-400 transition hover:bg-slate-800 hover:text-slate-200"
          title={t('common.themeToggle')}
          aria-label={t('common.themeToggle')}
        >
          {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </button>
      </div>

      <div className="w-full max-w-md">
        <div className="card-plain p-8 shadow-xl shadow-slate-900/10 dark:shadow-black/50">
          <div className="mb-8 flex flex-col items-center text-center">
            <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-xl bg-indigo-600 shadow-lg shadow-indigo-600/30">
              <ShieldCheck className="h-8 w-8 text-white" />
            </div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-100">VeriClaim</h1>
            <p className="mt-2 text-sm leading-relaxed text-slate-400">{t('login.subtitle')}</p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <div>
              <label htmlFor="username" className="label">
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
                  className="field ps-9"
                />
              </div>
            </div>
            <div>
              <label htmlFor="password" className="label">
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
                  className="field ps-9"
                />
              </div>
            </div>

            {error && (
              <div
                role="alert"
                className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-sm text-rose-300"
              >
                {error}
              </div>
            )}

            <button type="submit" disabled={submitting} className="btn-primary w-full py-2.5">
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

          {/* Encart comptes de démonstration */}
          <div className="mt-6 rounded-lg border border-slate-700/70 bg-slate-925 p-4">
            <p className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
              {t('login.demo')}
            </p>
            <div className="space-y-2">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.username}
                  type="button"
                  onClick={() => {
                    setUsername(acc.username);
                    setPassword(acc.password);
                    setError(null);
                  }}
                  className="w-full rounded-lg border border-slate-800 bg-slate-900 px-3 py-2.5 text-start transition hover:border-indigo-500/50 hover:bg-slate-800"
                  title={t('login.fill', { u: acc.username })}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium text-slate-200">{t(acc.labelKey)}</span>
                    <code className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-indigo-300">
                      {acc.username} / {acc.password}
                    </code>
                  </div>
                  <p className="mt-1 text-xs text-slate-500">{t(acc.descKey)}</p>
                </button>
              ))}
            </div>
          </div>
        </div>

        <p className="mt-6 text-center text-xs text-slate-500">{t('login.footer')}</p>
      </div>
    </div>
  );
}
