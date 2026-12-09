// Pure helpers for presenting evidence. No I/O, unit-tested in evidence.test.ts.
import type { Evidence, JsonValue, SourceType } from "./types";

export type Locator =
  | { kind: "pointer"; value: string } // claim.json#/incident/date
  | { kind: "line"; line: number } // estimate.txt#line=5
  | { kind: "page"; page: number } // estimate.pdf#page=2
  | { kind: "fragment"; value: string }; // anything else, e.g. damage.svg#left-door

export interface SourceRef {
  file: string;
  locator: Locator | null;
}

export function parseSourceRef(ref: string | undefined | null): SourceRef | null {
  if (!ref) return null;
  const hash = ref.indexOf("#");
  if (hash === -1) return { file: ref, locator: null };
  const file = ref.slice(0, hash);
  const fragment = ref.slice(hash + 1);
  if (fragment.startsWith("/")) return { file, locator: { kind: "pointer", value: fragment } };
  const line = /^line=(\d+)$/.exec(fragment);
  if (line) return { file, locator: { kind: "line", line: Number(line[1]) } };
  const page = /^page=(\d+)$/.exec(fragment);
  if (page) return { file, locator: { kind: "page", page: Number(page[1]) } };
  return { file, locator: fragment ? { kind: "fragment", value: fragment } : null };
}

export function describeLocator(locator: Locator | null): string | null {
  if (!locator) return null;
  switch (locator.kind) {
    case "pointer":
      return `field ${locator.value}`;
    case "line":
      return `line ${locator.line}`;
    case "page":
      return `page ${locator.page}`;
    case "fragment":
      return locator.value;
  }
}

export type ConfidenceLevel = "high" | "medium" | "low";

// Display bands only. They do not drive routing, which the backend owns.
export function confidenceLevel(confidence: number): ConfidenceLevel {
  if (confidence >= 0.9) return "high";
  if (confidence >= 0.7) return "medium";
  return "low";
}

export const SOURCE_LABELS: Record<SourceType, string> = {
  form: "Claim form",
  image: "Image",
  pdf: "Document",
  audio: "Audio",
  contract: "Contract",
};

export const SOURCE_ORDER: SourceType[] = ["form", "pdf", "image", "audio", "contract"];

export function groupBySource(evidences: Evidence[]): [SourceType, Evidence[]][] {
  const groups = new Map<SourceType, Evidence[]>();
  for (const ev of evidences) {
    const list = groups.get(ev.source_type) ?? [];
    list.push(ev);
    groups.set(ev.source_type, list);
  }
  return SOURCE_ORDER.filter((s) => groups.has(s)).map((s) => [s, groups.get(s)!]);
}

export interface Observation {
  field: string | null;
  value: JsonValue | undefined;
  method: string | null;
  sourceText: string | null;
  page: number | null;
  extra: [string, JsonValue][];
}

const KNOWN = new Set(["field", "value", "extraction_method", "source_text", "page", "line"]);

// Splits v1 attributes into known parts; legacy attributes end up in `extra`.
export function readObservation(ev: Evidence): Observation {
  const a = ev.attributes ?? {};
  return {
    field: typeof a.field === "string" ? a.field : null,
    value: "value" in a ? a.value : undefined,
    method: typeof a.extraction_method === "string" ? a.extraction_method : null,
    sourceText: typeof a.source_text === "string" ? a.source_text : null,
    page: typeof a.page === "number" ? a.page : null,
    extra: Object.entries(a).filter(([k]) => !KNOWN.has(k)),
  };
}

export function formatValue(value: JsonValue | undefined): string {
  if (value === undefined) return "—";
  if (value === null) return "unknown";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export interface DamageView {
  bbox: [number, number, number, number]; // normalized x_min, y_min, x_max, y_max
  label: string;
}

// Reads a vehicle_damage value with a valid normalized bbox; null otherwise.
export function readDamage(field: string | null, value: JsonValue | undefined): DamageView | null {
  if (field !== "vehicle_damage" || !value || typeof value !== "object" || Array.isArray(value)) return null;
  const box = value.bbox;
  if (!Array.isArray(box) || box.length !== 4 || !box.every((n) => typeof n === "number" && n >= 0 && n <= 1)) {
    return null;
  }
  const [x0, y0, x1, y1] = box as number[];
  if (x0 >= x1 || y0 >= y1) return null;
  const parts = [value.severity, value.damage_type, value.vehicle_part].filter((p) => typeof p === "string");
  return { bbox: [x0, y0, x1, y1], label: parts.join(" · ").replaceAll("_", " ") };
}

export interface Segment {
  text: string;
  match: boolean;
}

// Splits the original source text so the extracted part can be highlighted.
// Tries the literal value first, then everything after "Label:", then the whole line.
export function highlightSegments(sourceText: string, value: JsonValue | undefined): Segment[] {
  if (!sourceText) return [];
  if (value !== undefined && value !== null && typeof value !== "object") {
    const needle = String(value);
    const at = needle ? sourceText.indexOf(needle) : -1;
    if (at !== -1) {
      return [
        { text: sourceText.slice(0, at), match: false },
        { text: needle, match: true },
        { text: sourceText.slice(at + needle.length), match: false },
      ].filter((s) => s.text);
    }
  }
  const colon = sourceText.indexOf(":");
  if (colon !== -1 && sourceText.slice(colon + 1).trim()) {
    const head = sourceText.slice(0, colon + 1);
    const rest = sourceText.slice(colon + 1);
    const lead = rest.length - rest.trimStart().length;
    return [
      { text: head + rest.slice(0, lead), match: false },
      { text: rest.slice(lead), match: true },
    ];
  }
  return [{ text: sourceText, match: true }];
}
