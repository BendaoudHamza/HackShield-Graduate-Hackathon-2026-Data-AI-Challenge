export interface ClaimTracking {
  claim_id: string;
  status: "in_review" | "decided";
  created_at: string;
  decided_at: string | null;
  decision: "covered" | "not_covered" | null;
  reason: string | null;
}

export interface ReviewClaim extends ClaimTracking {
  submission: {
    policy_id: string;
    incident_type: "collision" | "mechanical_failure";
    incident_date: string;
    description: string;
    estimated_amount_eur: number;
  };
  attachments: { id: number; name: string; category: string; size: number }[];
}

export const incidentLabels = { collision: "Collision", mechanical_failure: "Panne mécanique" };

export function formatDate(value: string) {
  return new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium", timeZone: "UTC" }).format(new Date(value));
}

export function formatMoney(value: number) {
  return new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" }).format(value);
}

export async function portal<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api/portal/${path}`, { ...options, cache: "no-store" });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof data?.detail === "string" ? data.detail : "La demande n’a pas abouti. Réessayez.");
  }
  return data as T;
}
