import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { SseParser, merge, summarize, type ProcessingEvent } from "./timeline";

const recorded = (
  JSON.parse(readFileSync(path.resolve(__dirname, "../../../fixtures/phase4/processing.json"), "utf-8")) as {
    events: ProcessingEvent[];
  }
).events;

const block = (e: object & { id: number; stage: string }) => `id: ${e.id}\nevent: ${e.stage}\ndata: ${JSON.stringify(e)}\n\n`;

describe("SseParser", () => {
  it("parses events split across arbitrary chunks and skips heartbeats", () => {
    const text = block(recorded[0]) + ": heartbeat\n\n" + block(recorded[1]);
    const parser = new SseParser();
    const out: ProcessingEvent[] = [];
    for (let i = 0; i < text.length; i += 7) out.push(...parser.push(text.slice(i, i + 7)));
    expect(out.map((e) => e.id)).toEqual([1, 2]);
  });

  it("accepts CRLF line endings and ignores malformed data", () => {
    const parser = new SseParser();
    expect(parser.push("data: {not json}\r\n\r\n" + block(recorded[2]).replace(/\n/g, "\r\n"))).toHaveLength(1);
  });
});

describe("merge", () => {
  it("orders by id and drops duplicates resent after a reconnect", () => {
    const merged = merge(recorded.slice(0, 3), [recorded[2], recorded[1], recorded[3]]);
    expect(merged.map((e) => e.id)).toEqual([1, 2, 3, 4]);
  });
});

describe("summarize", () => {
  it("reports a completed run with every stage done and one receipt per attachment", () => {
    const s = summarize(recorded);
    expect(s.state).toBe("completed");
    expect(s.progress).toBe(100);
    expect(s.stages.every((x) => x.state === "done")).toBe(true);
    expect(s.agents.map((a) => a.filename)).toEqual(["claim.json", "repair-estimate.txt", "damage-left-side.svg"]);
    expect(s.stages.find((x) => x.stage === "classified")?.detail).toBe("3 attachments");
    expect(s.lastId).toBe(12);
  });

  it("marks the current stage active while running", () => {
    const s = summarize(recorded.slice(0, 5));
    expect(s.state).toBe("running");
    expect(s.progress).toBe(33);
    expect(s.stages.find((x) => x.state === "active")?.stage).toBe("extraction");
    expect(s.stages.find((x) => x.stage === "policy_assessed")?.state).toBe("pending");
  });

  it("marks the stage after the last one reached as failed", () => {
    const error = { ...recorded[6], id: 8, stage: "error", status: "failed", error: "processing_failed" };
    const s = summarize([...recorded.slice(0, 7), error]);
    expect(s.state).toBe("failed");
    expect(s.error).toBe("processing_failed");
    expect(s.stages.find((x) => x.stage === "evidence_validated")?.state).toBe("done");
    expect(s.stages.find((x) => x.stage === "policy_assessed")?.state).toBe("failed");
  });

  it("shows only the latest run after reprocessing", () => {
    const again = { id: 13, stage: "reprocess_queued", status: "queued", progress: 0 };
    const s = summarize([...recorded, again]);
    expect(s.state).toBe("running");
    expect(s.runs).toBe(2);
    expect(s.agents).toEqual([]);
    expect(s.stages[0].detail).toBe("new evidence");
  });

  it("waits when nothing has arrived", () => {
    expect(summarize([]).state).toBe("waiting");
  });
});
