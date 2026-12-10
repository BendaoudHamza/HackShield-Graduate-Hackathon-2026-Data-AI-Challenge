// Rendered on the server for every request, so the page always shows the live backend state.
export const dynamic = "force-dynamic";

type Health = { status: string; service: string; version: string };

async function getHealth(): Promise<Health | null> {
  // BACKEND_URL is set by compose.yaml (http://backend:8000). Outside Docker, the default is used.
  const base = process.env.BACKEND_URL ?? "http://localhost:8000";
  try {
    const response = await fetch(`${base}/health`, { cache: "no-store" });
    return response.ok ? ((await response.json()) as Health) : null;
  } catch {
    return null;
  }
}

export default async function Home() {
  const health = await getHealth();

  return (
    <main style={{ maxWidth: 640 }}>
      <h1>VeriClaim</h1>
      <p>Fictional data, prototype, not a real insurance decision.</p>
      <p>
        Backend:{" "}
        {health ? (
          <strong>
            {health.status} ({health.service} {health.version})
          </strong>
        ) : (
          <strong>unreachable</strong>
        )}
      </p>
    </main>
  );
}
