"use client";

import clsx from "clsx";
import Link from "next/link";

export type NodeState = "live" | "down" | "planned" | "checking";

export interface ChainNode {
  id: string;
  label: string;
  detail: string;
  state: NodeState;
  href?: string;
  count?: number | null;
  /** grid position in the 1100 x 340 drawing */
  x: number;
  y: number;
  w?: number;
  h?: number;
  emphasis?: "store" | "route";
}

const W = 1100;
const H = 340;
const NODE_W = 158;
const NODE_H = 58;

const STATE_LABEL: Record<NodeState, string> = {
  live: "opérationnel",
  down: "non connecté",
  planned: "prévu",
  checking: "vérification",
};

function box(n: ChainNode) {
  const w = n.w ?? NODE_W;
  const h = n.h ?? NODE_H;
  return { x: n.x, y: n.y, w, h, cx: n.x + w / 2, cy: n.y + h / 2 };
}

function edgePath(a: ChainNode, b: ChainNode) {
  const s = box(a);
  const t = box(b);
  const x1 = s.x + s.w;
  const x2 = t.x;
  const mid = (x1 + x2) / 2;
  return `M ${x1} ${s.cy} C ${mid} ${s.cy}, ${mid} ${t.cy}, ${x2} ${t.cy}`;
}

function Node({ n }: { n: ChainNode }) {
  const b = box(n);
  const style = {
    left: `${(b.x / W) * 100}%`,
    top: `${(b.y / H) * 100}%`,
    width: `${(b.w / W) * 100}%`,
    height: `${(b.h / H) * 100}%`,
  };
  const body = (
    <>
      <span className="flex items-center gap-1.5">
        <span
          aria-hidden
          className={clsx(
            "size-1.5 shrink-0 rounded-full",
            n.state === "live" && "bg-[#67e0f0]",
            n.state === "down" && "bg-[#ff8a7a]",
            n.state === "planned" && "border border-white/40",
            n.state === "checking" && "animate-pulse bg-white/40",
          )}
        />
        <span className="min-w-0 text-[0.78rem] font-medium leading-tight">{n.label}</span>
        {n.count != null && <span className="ml-auto pl-1 text-[0.95rem] font-semibold tabular-nums">{n.count}</span>}
      </span>
      <span className="mt-0.5 line-clamp-1 text-[0.66rem] leading-snug text-white/55">{n.detail}</span>
      <span className="sr-only">, {STATE_LABEL[n.state]}</span>
    </>
  );
  const cls = clsx(
    "absolute flex flex-col justify-center rounded-md border px-2 text-white transition-colors",
    n.emphasis === "store"
      ? "border-[#67e0f0]/60 bg-[#0e7490]/35"
      : n.state === "live"
        ? "border-white/18 bg-white/[0.06]"
        : "border-dashed border-white/15 bg-transparent text-white/60",
    n.href && "hover:border-[#67e0f0] hover:bg-white/10 focus-visible:outline-[#67e0f0]",
  );
  return n.href ? (
    <Link href={n.href} className={cls} style={style}>
      {body}
    </Link>
  ) : (
    <div className={cls} style={style}>
      {body}
    </div>
  );
}

/** Live drawing of the evidence chain, from attachments to routed decision. */
export function EvidenceChain({ nodes, edges }: { nodes: ChainNode[]; edges: [string, string][] }) {
  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
  return (
    <>
      {/* wide screens: the drawing */}
      <div className="relative hidden w-full md:block" style={{ aspectRatio: `${W} / ${H}` }}>
        <svg viewBox={`0 0 ${W} ${H}`} className="absolute inset-0 size-full" aria-hidden>
          {edges.map(([a, b]) => {
            const s = byId[a];
            const t = byId[b];
            if (!s || !t) return null;
            const live = s.state === "live" && t.state === "live";
            return (
              <path
                key={`${a}-${b}`}
                d={edgePath(s, t)}
                fill="none"
                stroke={live ? "#67e0f0" : "rgba(255,255,255,0.18)"}
                strokeOpacity={live ? 0.75 : 1}
                strokeWidth={live ? 1.6 : 1.2}
                strokeDasharray={live ? undefined : "4 5"}
              />
            );
          })}
        </svg>
        {nodes.map((n) => (
          <Node key={n.id} n={n} />
        ))}
      </div>
      {/* small screens: the same chain as an ordered list */}
      <ol className="space-y-2 md:hidden">
        {nodes.map((n) => (
          <li key={n.id} className="flex items-start gap-2 text-white">
            <span
              aria-hidden
              className={clsx(
                "mt-1.5 size-2 shrink-0 rounded-full",
                n.state === "live" ? "bg-[#67e0f0]" : n.state === "down" ? "bg-[#ff8a7a]" : "border border-white/40",
              )}
            />
            <div>
              <p className="text-sm font-medium">
                {n.href ? <Link href={n.href} className="underline-offset-2 hover:underline">{n.label}</Link> : n.label}
                {n.count != null && <span className="ml-2 tabular-nums">{n.count}</span>}
                <span className="ml-2 text-xs font-normal text-white/50">{STATE_LABEL[n.state]}</span>
              </p>
              <p className="text-xs text-white/55">{n.detail}</p>
            </div>
          </li>
        ))}
      </ol>
    </>
  );
}
