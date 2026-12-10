import { Fragment, type ReactNode } from 'react';

/**
 * A small, safe Markdown renderer for the draft letters: headings (#, ##, ###), "> " notes, "- " and "1. "
 * lists, paragraphs (single line breaks kept), and inline `code`, **bold** and *emphasis*. It builds React
 * elements only (never raw HTML), so letter text cannot inject markup.
 */

type Block =
  | { kind: 'heading'; level: number; text: string }
  | { kind: 'quote'; lines: string[] }
  | { kind: 'ul' | 'ol'; items: string[] }
  | { kind: 'p'; lines: string[] };

const HEADING = /^(#{1,3})\s+(.*)$/;
const BULLET = /^\s*[-*]\s+(.*)$/;
const NUMBERED = /^\s*\d+[.)]\s+(.*)$/;
const QUOTE = /^>\s?(.*)$/;
const INLINE = /(`[^`]+`|\*\*[^*]+\*\*|\*[^*\s][^*]*\*)/g;

export function parseBlocks(source: string): Block[] {
  const blocks: Block[] = [];
  // `open` is the block that the next line may extend; a blank line or a heading closes it.
  let open: Block | null = null;
  const start = (b: Block) => {
    blocks.push(b);
    open = b;
  };
  for (const raw of source.replace(/\r\n?/g, '\n').split('\n')) {
    const line = raw.trimEnd();
    // (cast: TypeScript does not see the assignment inside start() and would narrow `open` to null)
    const last = open as Block | null;
    const h = HEADING.exec(line);
    const q = QUOTE.exec(line);
    const item = BULLET.exec(line) ?? NUMBERED.exec(line);
    if (!line.trim()) {
      open = null;
    } else if (h) {
      blocks.push({ kind: 'heading', level: h[1].length, text: h[2] });
      open = null;
    } else if (q) {
      if (last?.kind === 'quote') last.lines.push(q[1]);
      else start({ kind: 'quote', lines: [q[1]] });
    } else if (item) {
      const kind = BULLET.test(line) ? 'ul' : 'ol';
      if (last?.kind === kind) last.items.push(item[1]);
      else start({ kind, items: [item[1]] });
    } else if ((last?.kind === 'ul' || last?.kind === 'ol') && /^\s{2,}\S/.test(raw)) {
      // An indented line continues the previous list item.
      last.items[last.items.length - 1] += ` ${line.trim()}`;
    } else if (last?.kind === 'p') {
      last.lines.push(line);
    } else {
      start({ kind: 'p', lines: [line] });
    }
  }
  return blocks;
}

export function Inline({ text }: { text: string }): ReactNode {
  const parts = text.split(INLINE);
  return parts.map((p, i) => {
    if (i % 2 === 0) return p ? <Fragment key={i}>{p}</Fragment> : null;
    if (p.startsWith('`')) return <code key={i}>{p.slice(1, -1)}</code>;
    if (p.startsWith('**')) {
      return (
        <strong key={i}>
          <Inline text={p.slice(2, -2)} />
        </strong>
      );
    }
    return (
      <em key={i}>
        <Inline text={p.slice(1, -1)} />
      </em>
    );
  });
}

function Lines({ lines }: { lines: string[] }) {
  return lines.map((l, i) => (
    <Fragment key={i}>
      {i > 0 && <br />}
      <Inline text={l} />
    </Fragment>
  ));
}

/**
 * Renders a letter in a letter-style panel. `headingLevel` is the HTML level used for "#" so the letter
 * fits the page outline ("##" is one level below, and so on, capped at h6).
 */
export function Markdown({
  source,
  headingLevel = 3,
  className = 'vc-letter-doc',
  label,
  lang,
}: {
  source: string;
  headingLevel?: number;
  className?: string;
  label?: string;
  lang?: string;
}) {
  const blocks = parseBlocks(source);
  return (
    <article className={className} aria-label={label} lang={lang}>
      {blocks.map((b, i) => {
        switch (b.kind) {
          case 'heading': {
            const level = Math.min(6, headingLevel + b.level - 1);
            const Tag = `h${level}` as 'h3';
            return (
              <Tag key={i} className={`vc-md-h${b.level}`}>
                <Inline text={b.text} />
              </Tag>
            );
          }
          case 'quote':
            return (
              <blockquote key={i} className="vc-md-note">
                <Lines lines={b.lines} />
              </blockquote>
            );
          case 'ul':
          case 'ol': {
            const List = b.kind;
            return (
              <List key={i} className="vc-md-list">
                {b.items.map((it, j) => (
                  <li key={j}>
                    <Inline text={it} />
                  </li>
                ))}
              </List>
            );
          }
          default:
            return (
              <p key={i}>
                <Lines lines={b.lines} />
              </p>
            );
        }
      })}
    </article>
  );
}
