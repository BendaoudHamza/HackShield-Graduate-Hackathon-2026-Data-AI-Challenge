"use client";

import { useState, useTransition } from "react";
import { Send } from "lucide-react";

import { askQuestion } from "@/app/claims/[id]/chat-actions";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { CHAT_LANGUAGES, abstained, chatError, clauseText, direction, modeLabel } from "@/lib/chat";
import type { ChatTurn } from "@/lib/types";

function Answer({ turn }: { turn: ChatTurn }) {
  const r = turn.response;
  const dir = direction(r.language);
  return (
    <div className="space-y-3 rounded-lg border bg-card p-4">
      {/* Server-authored text: rendered as text, never as HTML or Markdown. */}
      <p dir={dir} lang={r.language} className="whitespace-pre-line text-sm">
        {r.answer}
      </p>
      {r.clause_excerpts.length > 0 && (
        <div className="space-y-2">
          {r.clause_excerpts.map((c) => (
            <blockquote key={c.evidence_id} dir="auto" className="border-l-2 pl-3 text-sm text-muted-foreground">
              <span className="font-medium text-foreground">{c.clause_id}</span> {clauseText(c.text)}
            </blockquote>
          ))}
          <p className="text-xs text-muted-foreground">Clause text is quoted in the contract&apos;s original language.</p>
        </div>
      )}
      {r.sources.length > 0 && (
        <details className="text-xs">
          <summary className="cursor-pointer text-muted-foreground">
            {r.sources.length} cited source{r.sources.length === 1 ? "" : "s"}
          </summary>
          <ul className="mt-2 space-y-1">
            {r.sources.map((s) => (
              <li key={s.evidence_id} className="flex flex-wrap items-center gap-2">
                <Badge variant="outline">{s.source_type}</Badge>
                {s.field && <span>{s.field.replace(/_/g, " ")}</span>}
                <span className="break-all font-mono text-muted-foreground">{s.source_ref ?? s.evidence_id}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      <div className="flex flex-wrap gap-2 text-xs text-muted-foreground">
        {abstained(r) && <Badge variant="secondary">No supported answer</Badge>}
        <span>{modeLabel(r.mode)}</span>
        <span>· decision v{r.version}</span>
        {turn.validation && turn.validation !== "validated" && <span>· {turn.validation.replace(/_/g, " ")}</span>}
      </div>
    </div>
  );
}

export function ChatPanel({ claimId, initial, readOnly }: { claimId: string; initial: ChatTurn[]; readOnly: boolean }) {
  const [turns, setTurns] = useState<ChatTurn[]>(initial);
  const [question, setQuestion] = useState("");
  const [language, setLanguage] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const followUps = turns.at(-1)?.response.follow_ups ?? [];

  function ask(text: string) {
    const q = text.trim();
    if (!q || pending || readOnly) return;
    setError(null);
    start(async () => {
      const res = await askQuestion(claimId, q, language);
      if (res.ok) {
        setTurns((t) => [...t, { question: q, response: res.response }]);
        setQuestion("");
      } else {
        setError(chatError(res.reason));
      }
    });
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Ask about this claim</CardTitle>
        <CardDescription>
          Answers come only from this claim&apos;s audited evidence and policy clauses, with their sources. The assistant
          abstains when the evidence does not answer the question. English, French and Arabic.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {turns.length === 0 && <p className="text-sm text-muted-foreground">No question asked yet.</p>}
        <ol className="space-y-4">
          {turns.map((t, i) => (
            <li key={i} className="space-y-2">
              <p dir="auto" className="ml-auto w-fit max-w-[80%] rounded-lg bg-muted px-3 py-2 text-sm">
                {t.question}
              </p>
              <Answer turn={t} />
            </li>
          ))}
        </ol>

        {followUps.length > 0 && !readOnly && (
          <div className="flex flex-wrap gap-2">
            {followUps.map((f) => (
              <Button key={f} type="button" variant="outline" size="sm" disabled={pending} onClick={() => ask(f)}>
                <span dir="auto">{f}</span>
              </Button>
            ))}
          </div>
        )}

        {error && (
          <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
            {error}
          </p>
        )}
        {readOnly && <p className="rounded-md border border-dashed p-3 text-sm text-muted-foreground">{chatError("read_only")}</p>}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            ask(question);
          }}
          className="flex flex-wrap gap-2"
        >
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            maxLength={1000}
            dir="auto"
            disabled={readOnly || pending}
            placeholder="How was compensation calculated?"
            aria-label="Question"
            className="h-9 min-w-0 flex-1 rounded-md border bg-transparent px-3 text-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          />
          <select
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            disabled={readOnly || pending}
            aria-label="Answer language"
            className="h-9 rounded-md border bg-transparent px-2 text-sm"
          >
            {CHAT_LANGUAGES.map((l) => (
              <option key={l.value} value={l.value}>
                {l.label}
              </option>
            ))}
          </select>
          <Button type="submit" disabled={readOnly || pending || !question.trim()}>
            <Send className="size-4" aria-hidden /> {pending ? "Asking…" : "Ask"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
