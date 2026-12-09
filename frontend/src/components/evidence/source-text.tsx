import { highlightSegments } from "@/lib/evidence";
import type { JsonValue } from "@/lib/types";

// Shows the original document line with the extracted part highlighted.
export function SourceText({ text, value }: { text: string; value: JsonValue | undefined }) {
  const segments = highlightSegments(text, value);
  return (
    <blockquote dir="auto" className="rounded-md border-l-4 border-amber-400 bg-muted/60 px-3 py-2 font-mono text-xs leading-relaxed">
      {segments.map((s, i) =>
        s.match ? (
          <mark key={i} className="rounded bg-amber-200 px-0.5 text-foreground dark:bg-amber-500/40">
            {s.text}
          </mark>
        ) : (
          <span key={i}>{s.text}</span>
        ),
      )}
    </blockquote>
  );
}
