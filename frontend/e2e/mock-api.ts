import type { Page, Request, Route } from "@playwright/test";
import api from "./fixtures/api.json" with { type: "json" };

/**
 * Browser-side mock of /api/v1, built from real responses of the core API
 * (four official synthetic claims) and of the multimodal router. No network
 * call leaves the browser, so the tests never depend on MongoDB or OpenAI.
 */

type Fixture = typeof api;
type ClaimId = keyof Fixture["claim"];

export type ApiMode =
  | "online" // core API + multimodal router
  | "core_missing" // only the multimodal dev server: core routes answer 503 + x-vericlaim-service
  | "offline" // nothing answers
  | "review_unconfigured"; // core online, review routes refuse (no REVIEW_API_TOKEN)

export interface Recorded {
  method: string;
  path: string;
  headers: Record<string, string>;
  body: string | null;
}

const json = (route: Route, body: unknown, status = 200, headers: Record<string, string> = {}) =>
  route.fulfill({ status, contentType: "application/json", headers, body: JSON.stringify(body) });

const REVIEW_QUEUE = [
  {
    claim_id: "CLM-SYN-003",
    route: "fraud_review",
    reasons: ["Contradictions entre le formulaire et le devis : revue fraude, sans accusation automatique."],
    fraud_signals: [],
    queued_at: "2026-12-10T16:26:26Z",
  },
  {
    claim_id: "CLM-SYN-002",
    route: "human_review",
    reasons: ["Une pièce importante manque : le devis de réparation."],
    fraud_signals: [],
    queued_at: "2026-12-10T16:26:26Z",
  },
];

export async function mockApi(page: Page, mode: ApiMode = "online", overrides: Record<string, unknown> = {}): Promise<Recorded[]> {
  const calls: Recorded[] = [];

  // identity imposed by the Next.js review proxy (src/app/api/review/identity)
  await page.route("**/api/review/identity", (route) =>
    json(route, overrides["@review-identity"] ?? { reviewer_id: "reviewer-demo", configured: true }),
  );

  await page.route("**/api/v1/**", async (route: Route, request: Request) => {
    const url = new URL(request.url());
    const path = url.pathname.replace(/^\/api\/v1/, "");
    const method = request.method();
    calls.push({ method, path, headers: request.headers(), body: request.postData() });

    if (mode === "offline") return route.abort("connectionrefused");
    if (method === "GET" && path in overrides) return json(route, overrides[path]);

    // multimodal router (always served, also by the multimodal dev server)
    if (path === "/multimodal/capabilities") return json(route, api.capabilities);
    if (path === "/multimodal/measurements") return json(route, api.measurements);
    if (path === "/multimodal/analyze/document" && method === "POST") return json(route, api.analyze_document);
    if (path === "/multimodal/analyze/vision" && method === "POST") return json(route, api.analyze_vision);
    if (path === "/multimodal/analyze/audio" && method === "POST") return json(route, api.analyze_audio);

    if (mode === "core_missing") {
      return json(route, { detail: "API de décision non démarrée" }, 503, { "x-vericlaim-service": "multimodal-dev" });
    }

    if (path.startsWith("/reviews")) {
      if (mode === "review_unconfigured") return json(route, { detail: "review authentication is not configured" }, 503);
      if (path === "/reviews/pending") return json(route, REVIEW_QUEUE);
      if (path === "/reviews/history") return json(route, []);
      const r = path.match(/^\/reviews\/([^/]+)\/(decision|request-documents)$/);
      if (r && method === "POST") {
        const body = JSON.parse(request.postData() ?? "{}");
        return json(route, {
          review_id: "rev-e2e-0001",
          claim_id: decodeURIComponent(r[1]),
          reviewer_id: body.reviewer_id,
          action: r[2] === "decision" ? "confirm" : "request_documents",
          reason: body.reason,
          requested_documents: body.requested_documents ?? [],
          created_at: "2026-12-10T17:00:00Z",
        });
      }
    }

    if (path === "/health") return json(route, api.health);
    if (path === "/evaluation/metrics") return json(route, api.evaluation);
    if (path === "/attachments/allowed") return json(route, api.allowed);
    if (path === "/claims" && method === "GET") return json(route, api.claims);
    if (path === "/claims" && method === "POST") {
      const body = JSON.parse(request.postData() ?? "{}");
      return json(route, { claim_id: body.claim_id, state: "created" }, 202);
    }

    const m = path.match(/^\/claims\/([^/]+)(?:\/([a-z-]+))?$/);
    if (m) {
      const id = decodeURIComponent(m[1]);
      const sub = m[2];
      if (sub === "attachments" && method === "POST") return json(route, { claim_id: id, state: "created" }, 202);
      if (sub === "process" && method === "POST") {
        return json(route, { claim_id: id, state: "completed", run_id: "run-e2e-mock" }, 202);
      }
      const claim = api.claim[id as ClaimId];
      if (!claim) return json(route, { detail: "claim not found" }, 404);
      if (sub && sub in claim) return json(route, claim[sub as keyof typeof claim]);
    }

    return json(route, { detail: "Not Found" }, 404);
  });

  return calls;
}

export const fixtures = api;
