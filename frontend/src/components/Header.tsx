import { NavLink } from "react-router-dom";
import { api } from "../api/client";
import { useAsync } from "../lib/useAsync";
import { Icon } from "./ui";

const NAV = [
  { to: "/", label: "Dossiers", icon: "folder_open", end: true },
  { to: "/nouveau", label: "Nouveau dossier", icon: "add_circle", end: false },
  { to: "/evaluation", label: "Évaluation", icon: "monitoring", end: false },
];

/** Top bar: logo, navigation, LLM mode and API status (from `GET /health`). */
export function Header() {
  const health = useAsync(() => api.health());
  const llmOn = health.data?.llm.enabled && health.data.llm.configured;

  return (
    <header className="border-b border-outline bg-surface">
      <div className="mx-auto flex h-16 max-w-[1376px] items-center gap-8 px-8">
        <NavLink to="/" className="flex items-center gap-3">
          <img src="/axa-logo.png" alt="AXA" className="h-9 w-9" />
          <span className="text-lg font-bold text-primary">VeriClaim</span>
          <span className="hidden rounded-full bg-primary-tint px-2 py-0.5 text-xs text-primary lg:inline">
            Prototype – HackShield 2026
          </span>
        </NavLink>
        <nav className="flex h-full gap-1">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex items-center gap-2 border-b-2 px-3 text-sm font-semibold ${
                  isActive ? "border-axa-red text-primary" : "border-transparent text-muted hover:text-ink"
                }`
              }
            >
              <Icon name={item.icon} className="!text-[18px]" />
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-3 text-xs">
          {health.data && (
            <span
              title={llmOn ? `Modèle : ${health.data.llm.model}` : "Arbitre et lettre par règles (sans LLM)"}
              className={`rounded-full px-2.5 py-1 font-semibold ${llmOn ? "bg-info-tint text-primary" : "bg-neutral-tint text-on-neutral-tint"}`}
            >
              LLM : {llmOn ? "actif" : "mode déterministe"}
            </span>
          )}
          <span className="flex items-center gap-1.5 font-semibold" title={health.error?.message}>
            <span
              className={`h-2.5 w-2.5 rounded-full ${
                health.loading ? "bg-outline-strong" : health.error ? "bg-axa-red" : health.data?.status === "ok" ? "bg-success" : "bg-warning"
              }`}
            />
            {health.loading ? "API…" : health.error ? "API hors ligne" : health.data?.status === "ok" ? "API OK" : "API dégradée"}
          </span>
        </div>
      </div>
    </header>
  );
}
