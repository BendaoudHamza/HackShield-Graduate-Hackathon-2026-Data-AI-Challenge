import { plural, type Bar } from "@/lib/analytics";

// Horizontal bars for one series: a single hue, every bar labelled with its name and
// value, so the reading never depends on colour. The list itself is the table view.
export function BarList({
  bars,
  unit,
  format = (v) => v.toLocaleString("en-GB"),
  share = "max",
  mono = false,
}: {
  bars: Bar[];
  unit?: string; // singular noun, pluralized per value
  format?: (value: number) => string;
  share?: "max" | "value"; // "value" for rates already on 0..1
  mono?: boolean;
}) {
  if (bars.length === 0) return <p className="text-sm text-muted-foreground">No data.</p>;
  return (
    <ul className="space-y-3">
      {bars.map((bar) => {
        const width = Math.max(0, Math.min(1, share === "value" ? bar.value : bar.share));
        const text = unit ? plural(bar.value, unit) : format(bar.value);
        return (
          <li key={bar.key} title={`${bar.label}: ${text}`} className="space-y-1">
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className={mono ? "font-mono" : undefined}>{bar.label}</span>
              <span className="tabular-nums text-muted-foreground">{text}</span>
            </div>
            <div className="h-2 rounded-full bg-muted" aria-hidden>
              <div className="h-2 rounded-full bg-[#257de0]" style={{ width: `${width * 100}%`, minWidth: width > 0 ? 4 : 0 }} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}
