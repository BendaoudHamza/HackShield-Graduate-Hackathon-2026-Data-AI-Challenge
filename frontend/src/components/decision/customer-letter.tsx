"use client";

import { useState, useTransition } from "react";
import { Copy, Download, Mail } from "lucide-react";

import { renderLetter } from "@/app/claims/[id]/letter-actions";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { direction } from "@/lib/chat";
import { CATEGORY_LABELS, LETTER_LANGUAGES, letterFilename } from "@/lib/letter";
import type { ChatLanguage, CustomerLetter as Letter } from "@/lib/types";

export function CustomerLetter({ claimId }: { claimId: string }) {
  const [language, setLanguage] = useState<ChatLanguage>("en");
  const [letter, setLetter] = useState<Letter | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [pending, start] = useTransition();

  function render(lang: ChatLanguage) {
    setLanguage(lang);
    setError(null);
    setCopied(false);
    start(async () => {
      const res = await renderLetter(claimId, lang);
      if (res.ok) setLetter(res.letter);
      else {
        setLetter(null);
        setError(res.message);
      }
    });
  }

  function download() {
    if (!letter) return;
    const url = URL.createObjectURL(new Blob([letter.body], { type: "text/plain;charset=utf-8" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: letterFilename(claimId, letter.version, letter.language) });
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Mail className="size-5" aria-hidden /> Customer letter
        </CardTitle>
        <CardDescription>
          Generated from approved paragraphs for the effective disposition. It never includes reviewer notes, risk scores
          or confidential indicators. Each rendering is recorded in the audit trail. Nothing is sent to the customer.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap gap-2" role="group" aria-label="Letter language">
          {LETTER_LANGUAGES.map((l) => (
            <Button
              key={l.value}
              type="button"
              size="sm"
              variant={letter?.language === l.value ? "default" : "outline"}
              disabled={pending}
              onClick={() => render(l.value)}
            >
              {l.label}
            </Button>
          ))}
        </div>
        {pending && <p className="text-sm text-muted-foreground">Rendering…</p>}
        {error && (
          <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
            {error}
          </p>
        )}
        {letter && !pending && (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <Badge variant="outline">{CATEGORY_LABELS[letter.category] ?? letter.category}</Badge>
              <span>decision v{letter.version}</span>
              <span>· {letter.mode === "gemini" ? `paragraph order by ${letter.model ?? "Gemini"}` : "template"}</span>
            </div>
            <pre
              dir={direction(language)}
              lang={letter.language}
              className="max-h-96 overflow-auto whitespace-pre-wrap rounded-md border bg-muted/30 p-4 font-sans text-sm"
            >
              {letter.body}
            </pre>
            <div className="flex gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={async () => {
                  await navigator.clipboard.writeText(letter.body);
                  setCopied(true);
                }}
              >
                <Copy className="size-4" aria-hidden /> {copied ? "Copied" : "Copy"}
              </Button>
              <Button type="button" size="sm" variant="outline" onClick={download}>
                <Download className="size-4" aria-hidden /> Download .txt
              </Button>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
