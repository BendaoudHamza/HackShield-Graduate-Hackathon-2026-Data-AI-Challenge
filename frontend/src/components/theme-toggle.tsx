"use client";

/**
 * Dark / light switch. The choice is stored in localStorage ("vc-theme") and applied
 * as <html data-theme="light">; an inline script in the root layout applies it before
 * the first paint, so the page never flashes the wrong theme.
 */
import clsx from "clsx";
import { Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";

export type Theme = "dark" | "light";
export const THEME_KEY = "vc-theme";
const EVENT = "vc-theme-change";

function current(): Theme {
  return document.documentElement.dataset.theme === "light" ? "light" : "dark";
}

function subscribe(onChange: () => void) {
  window.addEventListener(EVENT, onChange);
  return () => window.removeEventListener(EVENT, onChange);
}

function apply(theme: Theme) {
  const root = document.documentElement;
  root.classList.add("theme-anim");
  if (theme === "light") root.dataset.theme = "light";
  else delete root.dataset.theme;
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch {
    /* storage unavailable: the choice lasts for this page only */
  }
  window.dispatchEvent(new Event(EVENT));
  window.setTimeout(() => root.classList.remove("theme-anim"), 320);
}

/** Script run before paint (string inlined in <head>). */
export const THEME_INIT_SCRIPT = `try{if(localStorage.getItem("${THEME_KEY}")==="light")document.documentElement.dataset.theme="light"}catch(e){}`;

export function ThemeToggle({ className }: { className?: string }) {
  const theme = useSyncExternalStore(subscribe, current, () => "dark" as Theme);
  const next: Theme = theme === "dark" ? "light" : "dark";
  return (
    <button
      type="button"
      onClick={() => apply(next)}
      aria-label={next === "light" ? "Passer en mode clair" : "Passer en mode sombre"}
      title={next === "light" ? "Mode clair" : "Mode sombre"}
      className={clsx(
        "inline-flex items-center gap-2 rounded-full border border-line-strong/70 bg-panel px-3 py-1.5 text-xs font-medium text-ink-soft transition-colors hover:border-evidence/50 hover:text-ink",
        className,
      )}
    >
      {theme === "dark" ? <Sun className="size-3.5" aria-hidden /> : <Moon className="size-3.5" aria-hidden />}
      <span className="hidden sm:inline">{next === "light" ? "Mode clair" : "Mode sombre"}</span>
    </button>
  );
}
