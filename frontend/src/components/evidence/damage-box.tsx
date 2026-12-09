import type { DamageView } from "@/lib/evidence";

// Schematic of where the detector placed the damage in the photo frame.
// The photo itself is not shown: raw attachments stay behind the backend.
export function DamageBox({ damage }: { damage: DamageView }) {
  const [x0, y0, x1, y1] = damage.bbox;
  const pct = (n: number) => `${(n * 100).toFixed(1)}%`;
  return (
    <figure className="space-y-1">
      <div
        className="relative aspect-[4/3] w-48 overflow-hidden rounded border bg-muted/50"
        role="img"
        aria-label={`Damage region ${damage.label} at x ${pct(x0)}–${pct(x1)}, y ${pct(y0)}–${pct(y1)} of the photo`}
      >
        <div
          className="absolute rounded-sm border-2 border-red-500 bg-red-500/15"
          style={{ left: pct(x0), top: pct(y0), width: pct(x1 - x0), height: pct(y1 - y0) }}
        />
      </div>
      <figcaption className="text-xs text-muted-foreground">Region in the photo frame · {damage.label}</figcaption>
    </figure>
  );
}
