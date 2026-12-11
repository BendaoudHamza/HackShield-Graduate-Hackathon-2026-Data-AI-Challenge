// The role chosen on /admin. There is no login: the role is kept in this browser and sent to the API in the
// X-VeriClaim-Role header, which only decides which actions the API accepts (see specs/002-admin-workspace).

import { useSyncExternalStore } from "react";

export type Role = "claims_handler" | "fraud_analyst" | "admin";

/** The three roles: the name shown, what the role is for, and the pages in its menu. */
export const ROLES: Record<Role, { label: string; summary: string; can: string[]; menu: { href: string; label: string }[] }> = {
  claims_handler: {
    label: "Claims handler",
    summary: "Reviews the claims sent to a person.",
    can: ["Read every claim and its evidence", "Confirm or override a decision (phase B)", "Sign letters (phase B)"],
    menu: [
      { href: "/admin/claims", label: "Claims" },
      { href: "/admin/policies", label: "Policies" },
      { href: "/admin/contract", label: "General conditions" },
    ],
  },
  fraud_analyst: {
    label: "Fraud analyst",
    summary: "Looks at the claims sent to fraud review.",
    can: ["Read every claim and its evidence", "Clear or confirm a suspicion (phase B)", "Never approves a payment"],
    menu: [
      { href: "/admin/claims", label: "Claims" },
      { href: "/admin/contract", label: "General conditions" },
    ],
  },
  admin: {
    label: "Admin",
    summary: "Sets up policies and contracts, and runs the agents.",
    can: ["Add a policy, upload a contract version", "Re-run an agent on a claim", "Reset the demo data"],
    menu: [
      { href: "/admin/claims", label: "Claims" },
      { href: "/admin/policies", label: "Policies" },
      { href: "/admin/contract", label: "General conditions" },
      { href: "/admin/operations", label: "Operations" },
    ],
  },
};

const KEY = "vericlaim.admin-role.v1";
const listeners = new Set<() => void>();

/** The role saved in this browser, or null before one is chosen. */
export function savedRole(): Role | null {
  const value = localStorage.getItem(KEY);
  return value && value in ROLES ? (value as Role) : null;
}

/** Save the role (null forgets it) and tell every component that shows it. */
export function chooseRole(role: Role | null) {
  if (role) localStorage.setItem(KEY, role);
  else localStorage.removeItem(KEY);
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("storage", listener); // another tab changed the role
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

/** The current role; the component shows the new one when it changes. Only for browser-only components. */
export function useRole(): Role | null {
  return useSyncExternalStore(subscribe, savedRole, () => null);
}
