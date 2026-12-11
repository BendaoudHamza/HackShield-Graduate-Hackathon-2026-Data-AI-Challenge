import type { NextRequest } from "next/server";

type Context = { params: Promise<{ path: string[] }> };

async function proxy(request: NextRequest, context: Context) {
  const { path } = await context.params;
  if (!path.every((segment) => /^[A-Za-z0-9_-]+$/.test(segment))) {
    return Response.json({ detail: "Cette route est introuvable." }, { status: 404 });
  }
  const backend = (process.env.BACKEND_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
  const url = `${backend}/portal/${path.map(encodeURIComponent).join("/")}`;
  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  const limit = 32 * 1024 * 1024;
  if (Number(request.headers.get("content-length")) > limit) {
    return Response.json({ detail: "Le dossier dépasse la taille maximale autorisée." }, { status: 413 });
  }

  try {
    const body = request.method === "GET" ? undefined : await request.arrayBuffer();
    if (body && body.byteLength > limit) {
      return Response.json({ detail: "Le dossier dépasse la taille maximale autorisée." }, { status: 413 });
    }
    const response = await fetch(url, {
      method: request.method, body, headers, cache: "no-store",
      signal: AbortSignal.timeout(25_000),
    });
    const forwarded = new Headers({ "cache-control": "no-store", "x-content-type-options": "nosniff" });
    for (const name of ["content-type", "content-disposition"]) {
      const value = response.headers.get(name);
      if (value) forwarded.set(name, value);
    }
    return new Response(response.body, { status: response.status, headers: forwarded });
  } catch {
    return Response.json({ detail: "Le service de dossiers est indisponible. Réessayez." }, { status: 502 });
  }
}

export const GET = proxy;
export const POST = proxy;
