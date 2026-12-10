import { api, ApiError } from "./client";

function mockFetch(impl: () => Promise<Response>) {
  vi.stubGlobal("fetch", vi.fn(impl));
}

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("returns the JSON body on success", async () => {
    mockFetch(async () => new Response(JSON.stringify([{ claim_id: "CLM-SYN-001" }]), { status: 200 }));
    await expect(api.cases()).resolves.toEqual([{ claim_id: "CLM-SYN-001" }]);
  });

  it("raises an ApiError with the backend detail", async () => {
    mockFetch(async () => new Response(JSON.stringify({ detail: "claim not found" }), { status: 404 }));
    const error = await api.claim("X").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(404);
    expect((error as ApiError).message).toBe("claim not found");
  });

  it("keeps the body of a 422 so the UI can show the error states", async () => {
    const body = { stored: true, run_id: 1, summary: {}, result: { claim_id: "X", decision: null } };
    mockFetch(async () => new Response(JSON.stringify(body), { status: 422 }));
    const error = (await api.submitClaim({ claim_id: "X" }, []).catch((e: unknown) => e)) as ApiError;
    expect(error.status).toBe(422);
    expect(error.body).toEqual(body);
  });

  it("reports an unreachable backend", async () => {
    mockFetch(async () => {
      throw new TypeError("Failed to fetch");
    });
    const error = (await api.health().catch((e: unknown) => e)) as ApiError;
    expect(error.status).toBe(0);
    expect(error.message).toContain("API injoignable");
  });
});
