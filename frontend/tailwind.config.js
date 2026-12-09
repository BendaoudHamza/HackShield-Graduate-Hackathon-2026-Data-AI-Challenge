/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // Palette branchée sur des variables CSS remappées par thème
        // (mode clair par défaut, mode sombre via la classe `dark`).
        slate: {
          50: 'rgb(var(--sl-50) / <alpha-value>)',
          100: 'rgb(var(--sl-100) / <alpha-value>)',
          200: 'rgb(var(--sl-200) / <alpha-value>)',
          300: 'rgb(var(--sl-300) / <alpha-value>)',
          400: 'rgb(var(--sl-400) / <alpha-value>)',
          500: 'rgb(var(--sl-500) / <alpha-value>)',
          600: 'rgb(var(--sl-600) / <alpha-value>)',
          700: 'rgb(var(--sl-700) / <alpha-value>)',
          800: 'rgb(var(--sl-800) / <alpha-value>)',
          850: 'rgb(var(--sl-850) / <alpha-value>)',
          900: 'rgb(var(--sl-900) / <alpha-value>)',
          925: 'rgb(var(--sl-925) / <alpha-value>)',
          950: 'rgb(var(--sl-950) / <alpha-value>)',
        },
        indigo: {
          200: 'rgb(var(--ac-indigo-200) / <alpha-value>)',
          300: 'rgb(var(--ac-indigo-300) / <alpha-value>)',
          400: 'rgb(var(--ac-indigo-400) / <alpha-value>)',
        },
        emerald: {
          200: 'rgb(var(--ac-emerald-200) / <alpha-value>)',
          300: 'rgb(var(--ac-emerald-300) / <alpha-value>)',
          400: 'rgb(var(--ac-emerald-400) / <alpha-value>)',
        },
        rose: {
          200: 'rgb(var(--ac-rose-200) / <alpha-value>)',
          300: 'rgb(var(--ac-rose-300) / <alpha-value>)',
          400: 'rgb(var(--ac-rose-400) / <alpha-value>)',
        },
        amber: {
          200: 'rgb(var(--ac-amber-200) / <alpha-value>)',
          300: 'rgb(var(--ac-amber-300) / <alpha-value>)',
          400: 'rgb(var(--ac-amber-400) / <alpha-value>)',
        },
        sky: {
          200: 'rgb(var(--ac-sky-200) / <alpha-value>)',
          300: 'rgb(var(--ac-sky-300) / <alpha-value>)',
          400: 'rgb(var(--ac-sky-400) / <alpha-value>)',
        },
        violet: {
          200: 'rgb(var(--ac-violet-200) / <alpha-value>)',
          300: 'rgb(var(--ac-violet-300) / <alpha-value>)',
          400: 'rgb(var(--ac-violet-400) / <alpha-value>)',
        },
      },
      fontFamily: {
        sans: [
          'Inter',
          'ui-sans-serif',
          'system-ui',
          '-apple-system',
          'Segoe UI',
          'Roboto',
          'Helvetica Neue',
          'Arial',
          'Noto Sans',
          'sans-serif',
        ],
      },
    },
  },
  plugins: [],
};
