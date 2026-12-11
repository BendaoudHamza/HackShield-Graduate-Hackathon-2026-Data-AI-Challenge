// The workspace roles and who is using it. Two modes, chosen on the server (VERICLAIM_REQUIRE_LOGIN):
// - no login (the default for now): the person picks a role on /admin; it is kept in a cookie the API reads;
// - login: the person signs in with a password; the API keeps the session in an HttpOnly cookie.
// Either way the API decides what each role may do. Nothing here is trusted by the server: it only shapes the menus.

import { useSyncExternalStore } from "react";

import { API_URL } from "@/portal/api";

export type Role = "claims_handler" | "fraud_analyst" | "admin";

/** One thing a role can do: available now, planned ("soon"), or a limit of the role ("never"). */
export interface Ability {
  text: string;
  status?: "soon";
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
  limits: string[];
  queue: Queue;
  open: string;
  menu: { href: string; label: string }[];
}> = {
  claims_handler: {
    label: "Claims handler",
    summary: "Reviews the claims the system could not decide alone.",
    can: [
      { text: "Read every claim and its evidence" },
      { text: "Confirm or override a decision, with a reason" },
      { text: "Download a claim file (not built yet)", status: "soon" },
      { text: "Sign settlement letters (not built yet)", status: "soon" },
    ],
    limits: ["Cannot change policies or the general conditions"],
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
      { text: "Download a claim file (not built yet)", status: "soon" },
      { text: "Clear or confirm a suspicion (not built yet)", status: "soon" },
    ],
    limits: ["Cannot approve a payment", "Cannot change policies or the general conditions"],
    queue: "fraud_review",
    open: "Open the fraud queue",
    menu: [
      { href: "/admin/claims", label: "Claims" },
      { href: "/admin/policies", label: "Policies" },
      { href: "/admin/contract", label: "General conditions" },
    ],
  },
  admin: {
    label: "Admin",
    summary: "Sets up policies and contracts, and keeps the system running.",
    can: [
      { text: "Add a policy, upload a contract version" },
      { text: "Confirm or override a decision, with a reason" },
      { text: "Have a claim read again" },
      { text: "Export the logs (not built yet)", status: "soon" },
      { text: "Reset the demo data" },
    ],
    limits: [],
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

export interface Staff {
  username: string;
  name: string;
  role: Role;
}

type SessionState =
  | { status: "loading" }
  | { status: "signed_out"; loginRequired: boolean }
  | { status: "signed_in"; loginRequired: boolean; staff: Staff };

/** The demo person of each role, when the workspace asks only for a role (the same as the server's DEMO_USERS). */
const PERSON: Record<Role, Staff> = {
  claims_handler: { username: "handler", name: "Claire Martin", role: "claims_handler" },
  fraud_analyst: { username: "analyst", name: "Karim Benali", role: "fraud_analyst" },
  admin: { username: "admin", name: "Sam Admin", role: "admin" },
};
const ROLE_COOKIE = "vericlaim_role";

function roleCookie(): Role | null {
  const value = document.cookie.split("; ").find((c) => c.startsWith(`${ROLE_COOKIE}=`))?.split("=")[1];
  return value && value in ROLES ? (value as Role) : null;
}

/** Whether the server asks for a password; true when it cannot be asked (the safe side). */
let loginRequired = true;

let state: SessionState = { status: "loading" };
let started = false;
const listeners = new Set<() => void>();

function set(next: SessionState) {
  state = next;
  listeners.forEach((listener) => listener());
}

/** Ask the API which mode it is in and who is using the workspace (the API answers from its cookie). */
export async function refreshSession(): Promise<void> {
  try {
    const mode = await fetch(`${API_URL}/auth/mode`);
    loginRequired = mode.ok ? ((await mode.json()) as { login_required: boolean }).login_required : true;
    if (!loginRequired && !roleCookie()) return set({ status: "signed_out", loginRequired });
    const answer = await fetch(`${API_URL}/auth/me`, { credentials: "include" });
    set(answer.ok ? { status: "signed_in", loginRequired, staff: (await answer.json()) as Staff } : { status: "signed_out", loginRequired });
  } catch {
    set({ status: "signed_out", loginRequired });
  }
}

/** Without login: work as this role (kept in a cookie for 8 hours, so the API and the photos get it). */
export function chooseRole(role: Role): Staff {
  document.cookie = `${ROLE_COOKIE}=${role}; path=/; max-age=${8 * 3600}; SameSite=Lax`;
  set({ status: "signed_in", loginRequired: false, staff: PERSON[role] });
  return PERSON[role];
}

/** Sign in; throws the API's message ("wrong username or password") on failure. */
export async function signIn(username: string, password: string): Promise<Staff> {
  const answer = await fetch(`${API_URL}/auth/login`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!answer.ok) {
    const body = await answer.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : `Server error (${answer.status})`);
  }
  const staff = (await answer.json()) as Staff;
  set({ status: "signed_in", loginRequired, staff });
  return staff;
}

/** End the session on the server (or forget the chosen role), then go back to the first screen. */
export async function signOut(): Promise<void> {
  if (loginRequired) await fetch(`${API_URL}/auth/logout`, { method: "POST", credentials: "include" }).catch(() => undefined);
  else document.cookie = `${ROLE_COOKIE}=; path=/; max-age=0; SameSite=Lax`;
  set({ status: "signed_out", loginRequired });
}

/** Called by the API client when the server answers 401: the session ended. */
export function sessionEnded() {
  if (state.status === "signed_in") set({ status: "signed_out", loginRequired });
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  if (!started) {
    started = true;
    void refreshSession();
  }
  return () => listeners.delete(listener);
}

/** The session: loading, signed out, or the signed-in person with their role. */
export function useSession(): SessionState {
  return useSyncExternalStore(subscribe, () => state, () => state);
}

/** The signed-in person's role, or null. */
export function useRole(): Role | null {
  const session = useSession();
  return session.status === "signed_in" ? session.staff.role : null;
}
