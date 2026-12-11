// The role chosen on /admin. There is no login: the role is kept in this browser and sent to the API in the
// X-VeriClaim-Role header, which only decides which actions the API accepts (see specs/002-admin-workspace).

import { useSyncExternalStore } from "react";

export type Role = "claims_handler" | "fraud_analyst" | "admin";

/** One thing a role can do: available now, planned ("soon"), or a limit of the role ("never"). */
export interface Ability {
  text: string;
  status?: "soon" | "never";
}

/**
 * Where a role starts in the claims list: the claims whose latest decision has this route, or every claim ("").
 * It is also what the role picker counts on each card.
 */
export type Queue = "" | "human_review" | "fraud_review" | "automatic" | "undecided";

/** The three roles: the name shown, what the role is for, what it can do, where it starts, and its menu. */
export const ROLES: Record<Role, {
  label: string;
  summary: string;
  can: Ability[];
  queue: Queue;
  open: string;
  menu: { href: string; label: string }[];
}> = {
  claims_handler: {
    label: "Claims handler",
    summary: "Reviews the claims the system could not decide alone.",
    can: [
      { text: "Read every claim and its evidence" },
      { text: "Confirm or override a decision", status: "soon" },
      { text: "Sign settlement letters", status: "soon" },
    ],
    queue: "human_review",
    open: "Open the review queue",
    menu: [
      { href: "/admin/claims", label: "Claims" },
      { href: "/admin/policies", label: "Policies" },
      { href: "/admin/contract", label: "General conditions" },
    ],
  },
  fraud_analyst: {
    label: "Fraud analyst",
    summary: "Investigates the claims flagged for possible fraud.",
    can: [
      { text: "Read every claim and its evidence" },
      { text: "Clear or confirm a suspicion", status: "soon" },
      { text: "Cannot approve a payment", status: "never" },
    ],
    queue: "fraud_review",
    open: "Open the fraud queue",
    menu: [
      { href: "/admin/claims", label: "Claims" },
      { href: "/admin/contract", label: "General conditions" },
    ],
  },
  admin: {
    label: "Admin",
    summary: "Sets up policies and contracts, and runs the agents.",
    can: [
      { text: "Add a policy, upload a contract version" },
      { text: "Re-run an agent on a claim" },
      { text: "Reset the demo data" },
    ],
    queue: "",
    open: "Open the workspace",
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
