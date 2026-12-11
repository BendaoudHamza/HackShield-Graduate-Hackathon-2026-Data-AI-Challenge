/**
 * Server-side proxy for the review routes of the core API.
 *
 * The core API requires `x-review-token` and `x-reviewer-id`. Both are added
 * here, on the Next.js server: the token never reaches the browser, and the
 * reviewer identity is imposed by the server (header AND body), so a browser
 * cannot act under another identity. Other /api/v1 routes keep going through
 * the plain rewrite in next.config.ts (route handlers take precedence over it).
 */
import { REVIEWER_ID } from "@/lib/review-identity";

const API_URL = process.env.VERICLAIM_API_URL ?? "http://127.0.0.1:8000";
const CLAIM_ID = /^[A-Za-z0-9][A-Za-z0-9-]{1,62}$/;

type Ctx = { params: Promise<{ path: string[] }> };

const json = (status: number, body: unknown) =>
  Response.json(body, { status, headers: { "cache-control": "no-store" } });

/** Only the four review routes of the contract are forwarded. */
function allowed(method: "GET" | "POST", path: string[]): boolean {
  if (method === "GET") return path.length === 1 && (path[0] === "pending" || path[0] === "history");
  return path.length === 2 && CLAIM_ID.test(path[0]) && (path[1] === "decision" || path[1] === "request-documents");
}

async function forward(method: "GET" | "POST", path: string[], body?: string): Promise<Response> {
  const token = process.env.REVIEW_API_TOKEN;
  if (!token) {
    return json(503, { detail: "Le jeton de revue n'est pas configuré sur le serveur de l'interface (REVIEW_API_TOKEN)." });
  }
  let upstream: Response;
  try {
    upstream = await fetch(`${API_URL}/api/v1/reviews/${path.map(encodeURIComponent).join("/")}`, {
      method,
      cache: "no-store",
      headers: {
        "content-type": "application/json",
        "x-review-token": token,
        "x-reviewer-id": REVIEWER_ID,
      },
      body,
    });
  } catch {
    // same wording as the dev proxy, so the client shows "Serveur injoignable"
    return json(500, { detail: "fetch failed: API VeriClaim injoignable" });
  }
  const text = await upstream.text();
  return new Response(text, {
    status: upstream.status,
    headers: { "content-type": upstream.headers.get("content-type") ?? "application/json", "cache-control": "no-store" },
  });
}

export async function GET(_request: Request, { params }: Ctx) {
  const { path } = await params;
  if (!allowed("GET", path)) return json(404, { detail: "Not Found" });
  return forward("GET", path);
}

/**
 * CSRF guard. This proxy adds the review token itself, so a page of another
 * site must not be able to make the reviewer's browser post here: a cross-site
 * <form> or "simple" fetch can send text/plain without any CORS preflight.
 * We require a JSON body (forces a preflight cross-origin) and, when the
 * browser tells us, a same-origin request.
 */
function crossSite(request: Request): boolean {
  const site = request.headers.get("sec-fetch-site");
  if (site && site !== "same-origin" && site !== "none") return true;
  const origin = request.headers.get("origin");
  if (!origin) return false;
  try {
    return new URL(origin).host !== request.headers.get("host");
  } catch {
    return true;
  }
}

export async function POST(request: Request, { params }: Ctx) {
  const { path } = await params;
  if (!allowed("POST", path)) return json(404, { detail: "Not Found" });
  if (crossSite(request)) return json(403, { detail: "Requête d'un autre site refusée." });
  if (!(request.headers.get("content-type") ?? "").toLowerCase().startsWith("application/json")) {
    return json(415, { detail: "Le corps doit être envoyé en application/json." });
  }
  let payload: Record<string, unknown>;
  try {
    const parsed: unknown = await request.json();
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("not an object");
    payload = parsed as Record<string, unknown>;
  } catch {
    return json(422, { detail: "Corps de requête JSON invalide." });
  }
  // the identity comes from the server, never from the browser
  return forward("POST", path, JSON.stringify({ ...payload, reviewer_id: REVIEWER_ID }));
}
