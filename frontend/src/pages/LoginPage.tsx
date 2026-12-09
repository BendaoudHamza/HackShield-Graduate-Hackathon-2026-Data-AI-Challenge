/** Page de connexion : carte centrée sombre + comptes de démonstration. */
import { useState, type FormEvent } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { KeyRound, Loader2, LogIn, ShieldCheck, UserRound } from 'lucide-react';
import { useAuth } from '../auth';
import { ApiError } from '../api';
import { useToast } from '../components/Toast';

const DEMO_ACCOUNTS = [
  {
    username: 'admin',
    password: 'admin-vericlaim',
    role: 'admin',
    label: 'Administrateur',
    description: 'Accès complet, lancement des évaluations.',
  },
  {
    username: 'ajusteur',
    password: 'ajusteur-vericlaim',
    role: 'adjuster',
    label: 'Ajusteur',
    description: 'Portail de revue humaine des dossiers à risque.',
  },
];

export default function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const toast = useToast();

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
      toast.push(`Bienvenue, ${user.display_name}.`, 'success');
      navigate(from, { replace: true });
    } catch (err) {
      const message =
        err instanceof ApiError ? err.message : 'Connexion impossible, veuillez réessayer.';
      setError(message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-950 px-4 py-10">
      <div className="w-full max-w-md">
        <div className="card-plain p-8 shadow-2xl shadow-black/50">
          <div className="mb-8 flex flex-col items-center text-center">
            <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-xl bg-indigo-600 shadow-lg shadow-indigo-950">
              <ShieldCheck className="h-8 w-8 text-white" />
            </div>
            <h1 className="text-2xl font-semibold tracking-tight text-white">VeriClaim</h1>
            <p className="mt-2 text-sm leading-relaxed text-slate-400">
              HackShield Graduate Hackathon E2 — prototype d'arbitrage de sinistres
            </p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <div>
              <label htmlFor="username" className="label">
                Identifiant
              </label>
              <div className="relative">
                <UserRound className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
                <input
                  id="username"
                  name="username"
                  type="text"
                  autoComplete="username"
                  required
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="ex. admin"
                  className="field pl-9"
                />
              </div>
            </div>
            <div>
              <label htmlFor="password" className="label">
                Mot de passe
              </label>
              <div className="relative">
                <KeyRound className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
                <input
                  id="password"
                  name="password"
                  type="password"
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Mot de passe"
                  className="field pl-9"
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
                  Connexion en cours…
                </>
              ) : (
                <>
                  <LogIn className="h-4 w-4" aria-hidden />
                  Connexion
                </>
              )}
            </button>
          </form>

          {/* Encart comptes de démonstration */}
          <div className="mt-6 rounded-lg border border-slate-700/70 bg-slate-925 p-4">
            <p className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
              Comptes de démonstration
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
                  className="w-full rounded-lg border border-slate-800 bg-slate-900 px-3 py-2.5 text-left transition hover:border-indigo-500/50 hover:bg-slate-800"
                  title={`Remplir le formulaire avec le compte ${acc.username}`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium text-slate-200">{acc.label}</span>
                    <code className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-indigo-300">
                      {acc.username} / {acc.password}
                    </code>
                  </div>
                  <p className="mt-1 text-xs text-slate-500">{acc.description}</p>
                </button>
              ))}
            </div>
          </div>
        </div>

        <p className="mt-6 text-center text-xs text-slate-600">
          Pipeline déterministe multi-agents · EvidenceStore contractuel · score de fraude explicable
        </p>
      </div>
    </div>
  );
}
