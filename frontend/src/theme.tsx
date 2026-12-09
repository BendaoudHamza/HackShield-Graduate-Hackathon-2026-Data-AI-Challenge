/**
 * Gestion du thème clair / sombre (light mode par défaut).
 * - Persisté dans localStorage (« vericlaim.theme »)
 * - Applique / retire la classe `dark` sur <html> (Tailwind darkMode: 'class')
 * - Expose aussi la palette des graphiques Recharts adaptée au thème courant.
 */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

export type Theme = 'light' | 'dark';

const STORAGE_KEY = 'vericlaim.theme';

function readInitialTheme(): Theme {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === 'light' || stored === 'dark') return stored;
  } catch {
    /* stockage indisponible : défaut */
  }
  return 'light';
}

interface ThemeContextValue {
  theme: Theme;
  isDark: boolean;
  setTheme: (t: Theme) => void;
  toggleTheme: () => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<Theme>(readInitialTheme);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle('dark', theme === 'dark');
    try {
      localStorage.setItem(STORAGE_KEY, theme);
    } catch {
      /* ignore */
    }
  }, [theme]);

  const setTheme = useCallback((t: Theme) => setThemeState(t), []);
  const toggleTheme = useCallback(
    () => setThemeState((prev) => (prev === 'dark' ? 'light' : 'dark')),
    [],
  );

  const value = useMemo(
    () => ({ theme, isDark: theme === 'dark', setTheme, toggleTheme }),
    [theme, setTheme, toggleTheme],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error('useTheme doit être utilisé dans <ThemeProvider>');
  return ctx;
}

/* ------------------------------------------------------------------ */
/* Palette des graphiques (Recharts / SVG) adaptée au thème courant.   */
/* ------------------------------------------------------------------ */

export interface ChartTheme {
  /** Grille de fond des axes */
  grid: string;
  /** Couleur des libellés d'axes */
  axis: string;
  /** Style de l'infobulle */
  tooltip: {
    backgroundColor: string;
    border: string;
    borderRadius: string;
    fontSize: string;
    color: string;
  };
  /** Piste (fond) des jauges */
  track: string;
  /** Marqueur de seuil sur les jauges */
  marker: string;
}

const LIGHT_CHART: ChartTheme = {
  grid: '#e2e8f0',
  axis: '#64748b',
  tooltip: {
    backgroundColor: '#ffffff',
    border: '1px solid #e2e8f0',
    borderRadius: '10px',
    fontSize: '13px',
    color: '#0f172a',
  },
  track: '#e2e8f0',
  marker: '#0f172a',
};

const DARK_CHART: ChartTheme = {
  grid: '#1e293b',
  axis: '#94a3b8',
  tooltip: {
    backgroundColor: '#0f172a',
    border: '1px solid #334155',
    borderRadius: '10px',
    fontSize: '13px',
    color: '#e2e8f0',
  },
  track: '#1e293b',
  marker: '#f8fafc',
};

export function useChartTheme(): ChartTheme {
  const { isDark } = useTheme();
  return isDark ? DARK_CHART : LIGHT_CHART;
}
