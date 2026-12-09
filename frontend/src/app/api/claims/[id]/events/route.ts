// Same-origin proxy for the processing timeline stream. The browser cannot call the
// backend directly: the investigator credential is added here, on the server.
import { openEventStream } from "@/lib/api";

export const dynamic = "force-dynamic";

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const lastId = Number(request.headers.get("last-event-id") ?? "0");
  const upstream = await openEventStream(decodeURIComponent(id), Number.isInteger(lastId) && lastId >= 0 ? lastId : 0, request.signal);
  if (!upstream.ok) return Response.json({ detail: upstream.reason }, { status: upstream.status });
  return new Response(upstream.body, {
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
}
