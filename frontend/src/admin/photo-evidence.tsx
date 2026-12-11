"use client";

import { fileUrl, type AdminFile, type Evidence } from "./api";
import { Badge, fileName } from "./ui";

type Box = [number, number, number, number];

/** 'left_fender' -> 'left fender', 'front-bumper' -> 'front bumper'. */
function partWords(name: string) {
  return name.replaceAll("_", " ").replaceAll("-", " ");
}

/** Every part a damage box touches, the most covered first (empty for records written before parts were kept). */
function partsOf(record: Evidence): string[] {
  const parts = record.attributes.parts;
  return Array.isArray(parts) ? parts.filter((p): p is string => typeof p === "string") : [];
}

/** 'dent · front bumper +2 · 0.82': what the box shows, the part it is on (and how many more it touches), and the
 * damage model's score. */
function boxLabel(record: Evidence) {
  const a = record.attributes;
  const what = String(a.damage_type ?? "damage").replaceAll("_", " ");
  const parts = partsOf(record);
  const main = typeof a.panel === "string"
    ? `${typeof a.side === "string" ? `${a.side} ` : ""}${a.panel.replaceAll("-", " ")}`
    : parts.length > 0 ? partWords(parts[0]) : "panel unknown";
  const more = Math.max(0, parts.length - 1);
  return `${what} · ${main}${more > 0 ? ` +${more}` : ""} · ${record.confidence.toFixed(2)}`;
}

/** The parts with confirmed damage on this photo, then those with possible damage only. */
function damagedParts(records: Evidence[]) {
  const confirmed = new Set(records.filter((r) => r.attributes.level === "damage").flatMap(partsOf));
  const possible = new Set(records.filter((r) => r.attributes.level === "possible").flatMap(partsOf)
    .filter((p) => !confirmed.has(p)));
  return { confirmed: [...confirmed].map(partWords), possible: [...possible].map(partWords) };
}

/**
 * One photo (or drawing) of a claim, with every damage box the image agent stored drawn on it, then the
 * agent's sentences about it. Boxes are placed in percent of the photo's size, so they follow the photo when
 * it is shown smaller. Confirmed damage has a solid red frame, possible damage a dashed orange one.
 */
export function PhotoEvidence({ claimId, file, records }: { claimId: string; file: AdminFile; records: Evidence[] }) {
  const imageSize = records.map((r) => r.attributes.image_size).find(Array.isArray) as [number, number] | undefined;
  const boxes = records.filter((r) => Array.isArray(r.attributes.box_px));
  const parts = damagedParts(boxes);
  return (
    <figure className="space-y-3">
      <div className="relative inline-block max-w-full overflow-hidden rounded-[var(--radius-field)] border border-line bg-paper-2/50">
        {/* The photo comes from our own API; next/image would need it configured as a remote image source. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={fileUrl(claimId, file.path)} alt={`${fileName(file.path)}, sent with claim ${claimId}`}
             className="block max-h-[440px] w-auto max-w-full" />
        {imageSize && boxes.map((r) => {
          const [x1, y1, x2, y2] = r.attributes.box_px as Box;
          const [w, h] = imageSize;
          const confirmed = r.attributes.level === "damage";
          return (
            <div
              key={r.evidence_id}
              className={`absolute border-2 ${confirmed ? "border-rose-500" : "border-dashed border-amber-400"}`}
              style={{ left: `${(x1 / w) * 100}%`, top: `${(y1 / h) * 100}%`, width: `${((x2 - x1) / w) * 100}%`,
                       height: `${((y2 - y1) / h) * 100}%` }}
            >
              <span className={`absolute left-[-2px] top-[-2px] -translate-y-full whitespace-nowrap rounded-t px-1.5 py-0.5 text-[12px] font-medium ${
                confirmed ? "bg-rose-600 text-white" : "bg-amber-400 text-ink"}`}>
                {boxLabel(r)}
              </span>
            </div>
          );
        })}
      </div>
      <figcaption>
        <div className="mb-2 flex flex-wrap items-center gap-2 text-[14px] text-ink-2">
          <span className="font-medium text-ink">{fileName(file.path)}</span>
          <Badge>{file.detected_type === "svg" ? "drawing" : "photo"}</Badge>
          {file.quality === "low" && <Badge tone="amber">low quality</Badge>}
          {boxes.length > 0 && <span>{boxes.length} damage box{boxes.length > 1 ? "es" : ""}</span>}
        </div>
        {(parts.confirmed.length > 0 || parts.possible.length > 0) && (
          <p className="mb-2 text-[14px] text-slate-800">
            <span className="font-medium">Damaged parts: </span>
            {parts.confirmed.join(", ") || "none confirmed"}
            {parts.possible.length > 0 && <span className="text-slate-500"> · possibly {parts.possible.join(", ")}</span>}
          </p>
        )}
        {records.length === 0 ? (
          <p className="text-[14px] text-ink-3">The image agent has not written anything about this file.</p>
        ) : (
          <ul className="space-y-1.5">
            {records.map((r) => (
              <li key={r.evidence_id} className="flex flex-col gap-0.5 text-[14px] sm:flex-row sm:items-start sm:justify-between sm:gap-4">
                <span className="text-ink">{r.claim}</span>
                <span className="shrink-0 text-[12.5px] text-ink-3 tabular">{Math.round(r.confidence * 100)}% sure</span>
              </li>
            ))}
          </ul>
        )}
      </figcaption>
    </figure>
  );
}
