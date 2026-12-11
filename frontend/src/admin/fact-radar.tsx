"use client";

import { useEffect, useRef, useState } from "react";

import type { Evidence } from "./api";
import { Badge, Card } from "./ui";

/**
 * "Every fact found" as a radar: one spoke per fact, and how far the point sits from the centre is how sure the
 * agent is (0% at the centre, 100% on the outer ring). A full circle means every fact is certain; a dent is a fact
 * to check. The facts are grouped by where they come from (form, contract, photos, documents, voice). Pointing at
 * a fact, or moving to it with the keyboard, shows it whole under the chart; the list below has every fact too.
 */

const SERIES = "#00899b"; // one series: the teal (checked: lightness, chroma and 3:1 contrast on white)
const GRID = "#dde3e8";
const RIM = "#b8c4d0";
const SOURCE_ORDER = ["form", "contract", "image", "pdf", "audio"];
const SOURCE_LABEL: Record<string, string> = {
  form: "Form", contract: "Contract", image: "Photo", pdf: "Document", audio: "Voice",
};
const UNSURE = 0.5; // under this, a fact is counted as "not sure"

const W = 760;
const H = 520;
const CX = W / 2;
const CY = H / 2;
const R = 200;

// The first word of a fact's id, as it reads in a name ("" drops it: the rest of the id already says it).
const PREFIX: Record<string, string> = { form: "", pdf: "", image: "photo", audio: "voice", policy: "policy", contract: "contract" };

/** A short name for a fact from its id: ev-form-incident-date -> "Incident date", ev-policy-found -> "Policy found". */
export function factName(id: string): string {
  const words = id.replace(/^ev-/, "").split("-");
  if (words.length > 1 && words[0] in PREFIX) words.splice(0, 1, ...(PREFIX[words[0]] ? [PREFIX[words[0]]] : []));
  const text = words.join(" ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The name on at most two lines of about 16 characters, cut with an ellipsis beyond. */
function lines(name: string): string[] {
  const out: string[] = [];
  for (const word of name.split(" ")) {
    const last = out.length - 1;
    if (last >= 0 && (out[last] + " " + word).length <= 16) out[last] += " " + word;
    else out.push(word);
  }
  if (out.length > 2) return [out[0], `${out[1].slice(0, 14)}…`];
  return out;
}

function sorted(evidences: Evidence[]): Evidence[] {
  const rank = (s: string) => (SOURCE_ORDER.indexOf(s) + 1 || SOURCE_ORDER.length + 1);
  return [...evidences].sort((a, b) => rank(a.source_type) - rank(b.source_type)
    || a.evidence_id.localeCompare(b.evidence_id));
}

const percent = (v: number) => `${Math.round(v * 100)}%`;

function point(i: number, n: number, radius: number) {
  const angle = -Math.PI / 2 + (2 * Math.PI * i) / n; // the first spoke points up, then clockwise
  return { x: CX + radius * Math.cos(angle), y: CY + radius * Math.sin(angle), cos: Math.cos(angle), sin: Math.sin(angle) };
}

function Radar({ facts, active, onActive }: { facts: Evidence[]; active: number | null; onActive: (i: number | null) => void }) {
  const n = facts.length;
  const points = facts.map((f, i) => point(i, n, R * Math.max(0, Math.min(1, f.confidence))));
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full min-w-[600px]" role="group"
         aria-label={`Radar of ${n} facts: how sure each one is, from 0% at the centre to 100% on the edge`}>
      {[0.25, 0.5, 0.75].map((r) => (
        <circle key={r} cx={CX} cy={CY} r={R * r} fill="none" stroke={GRID} strokeWidth={1} />
      ))}
      <circle cx={CX} cy={CY} r={R} fill="none" stroke={RIM} strokeWidth={1.5} />
      {facts.map((_, i) => {
        const end = point(i, n, R);
        return <line key={i} x1={CX} y1={CY} x2={end.x} y2={end.y} stroke={active === i ? "#5f6f7e" : GRID}
                     strokeWidth={active === i ? 1.5 : 1} />;
      })}
      {/* the scale, inside the rings, between the first two spokes */}
      {[0.5, 1].map((r) => {
        const at = point(0.5, n, R * r - 10);
        return <text key={r} x={at.x} y={at.y} fontSize={11} fill="#5f6f7e" textAnchor="middle">{percent(r)}</text>;
      })}
      <polygon points={points.map((p) => `${p.x},${p.y}`).join(" ")} fill={SERIES} fillOpacity={0.22}
               stroke={SERIES} strokeWidth={2} strokeLinejoin="round" />
      {facts.map((f, i) => {
        const p = points[i];
        const label = point(i, n, R + 16);
        const anchor = label.cos > 0.2 ? "start" : label.cos < -0.2 ? "end" : "middle";
        const parts = lines(factName(f.evidence_id));
        const dy = label.sin < -0.5 ? -(parts.length - 1) * 14 : label.sin > 0.5 ? 10 : 4 - (parts.length - 1) * 7;
        const on = active === i;
        return (
          <g key={f.evidence_id} tabIndex={0} role="img" className="cursor-pointer outline-none"
             aria-label={`${factName(f.evidence_id)}: ${percent(f.confidence)} sure. ${f.claim}`}
             onPointerEnter={() => onActive(i)} onFocus={() => onActive(i)} onClick={() => onActive(i)}>
            {/* the hit area: the whole spoke and its label, bigger than the 8px point */}
            <line x1={CX} y1={CY} x2={label.x} y2={label.y} stroke="transparent" strokeWidth={18} />
            <circle cx={p.x} cy={p.y} r={14} fill="transparent" />
            <circle cx={p.x} cy={p.y} r={on ? 6 : 4} fill={SERIES} stroke="#fff" strokeWidth={2} />
            {on && <circle cx={p.x} cy={p.y} r={10} fill="none" stroke="#1a2b3b" strokeWidth={2} />}
            <text x={label.x} y={label.y + dy} textAnchor={anchor} fontSize={12}
                  fill={on ? "#1a2b3b" : "#314352"} fontWeight={on ? 600 : 400}>
              {parts.map((part, k) => <tspan key={k} x={label.x} dy={k ? 14 : 0}>{part}</tspan>)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

/** The fact pointed at, whole: how sure first, then what it says and where it comes from. */
function Readout({ fact }: { fact: Evidence | null }) {
  if (!fact) {
    return <p className="text-[14px] text-ink-3">Point at a fact, or move to it with the Tab key, to read it here.</p>;
  }
  return (
    <div aria-live="polite">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[20px] font-semibold tabular-nums text-ink">{percent(fact.confidence)}</span>
        <span className="text-[14px] text-ink-2">sure</span>
        <Badge>{SOURCE_LABEL[fact.source_type] ?? fact.source_type}</Badge>
        {fact.confidence < UNSURE && <Badge tone="amber">Not sure: check it</Badge>}
      </div>
      <p className="mt-1.5 text-[15px] leading-relaxed text-ink">{fact.claim}</p>
      <p className="mt-0.5 font-mono text-[12px] text-ink-3">{fact.evidence_id}</p>
    </div>
  );
}

/** The facts as a table: the same data as the radar, for reading in order and for the screen reader. */
function FactList({ facts }: { facts: Evidence[] }) {
  return (
    <div className="relative -mx-5 overflow-x-auto">
      <table className="w-full min-w-[640px] text-left text-[14px]">
        <thead className="text-[12px] font-semibold tracking-wide text-ink-3">
          <tr><th className="px-5 py-2">Fact</th><th className="px-3 py-2">Source</th><th className="px-5 py-2 text-right">Sure</th></tr>
        </thead>
        <tbody className="divide-y divide-line">
          {facts.map((e) => (
            <tr key={e.evidence_id} className="align-top">
              <td className="px-5 py-2.5">
                <div className="text-ink">{e.claim}</div>
                <div className="mt-0.5 font-mono text-[12px] text-ink-3">{e.evidence_id}</div>
              </td>
              <td className="px-3 py-2.5"><Badge>{e.source_type}</Badge></td>
              <td className="px-5 py-2.5 text-right tabular-nums">{e.confidence.toFixed(2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function FactRadar({ evidences }: { evidences: Evidence[] }) {
  const facts = sorted(evidences);
  const [active, setActive] = useState<number | null>(null);
  const unsure = facts.filter((f) => f.confidence < UNSURE).length;
  const scroller = useRef<HTMLDivElement>(null);
  // On a phone the chart is wider than the screen: start with its centre in view.
  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollLeft = (el.scrollWidth - el.clientWidth) / 2;
  }, []);
  const sub = "How sure each fact is: 0% at the centre, 100% on the edge. The decision reads these facts and nothing else.";
  return (
    <Card title={`Every fact found (${facts.length})`} sub={sub}>
      {facts.length === 0 ? <p className="text-[15px] text-ink-3">No fact yet.</p> : (
        <>
          <p className="mb-2 text-[14px] text-ink-2">
            {unsure === 0 ? "Every fact is at least 50% sure." : `${unsure} fact${unsure === 1 ? " is" : "s are"} under 50% sure: the dents in the shape.`}
          </p>
          {facts.length >= 3 && (
            <div ref={scroller} className="relative -mx-5 overflow-x-auto px-5" onPointerLeave={() => setActive(null)}>
              <Radar facts={facts} active={active} onActive={setActive} />
            </div>
          )}
          <div id="fact-readout" className="mt-2 min-h-[88px] rounded-[12px] border border-line bg-paper/40 p-4">
            <Readout fact={active == null ? null : facts[active]} />
          </div>
          <details className="mt-4">
            <summary className="cursor-pointer text-[14px] font-semibold text-ink">Show the facts as a list</summary>
            <div className="mt-3"><FactList facts={facts} /></div>
          </details>
        </>
      )}
    </Card>
  );
}
