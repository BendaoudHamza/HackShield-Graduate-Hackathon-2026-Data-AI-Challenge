import { useState } from "react";
import type { Letter } from "../../api/types";
import { Badge, Button, EvidenceChip } from "../../components/ui";

/** The letter to the policyholder, with a copy button. */
export function LetterTab({ letter, method }: { letter: Letter | null; method: "template" | "llm" | null }) {
  const [copied, setCopied] = useState(false);
  if (!letter) return <p className="text-muted">Aucune lettre : le dossier n'a pas de décision.</p>;

  async function copy() {
    if (!letter) return;
    try {
      await navigator.clipboard.writeText(`${letter.subject}\n\n${letter.body}`);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Badge tone={method === "llm" ? "info" : "neutral"}>{method === "llm" ? "Rédigée par LLM" : "Modèle de lettre"}</Badge>
          <span className="text-sm text-muted">Langue : {letter.language}</span>
        </div>
        <Button variant="secondary" icon={copied ? "check" : "content_copy"} onClick={() => void copy()}>
          {copied ? "Copié" : "Copier"}
        </Button>
      </div>
      <article className="mx-auto max-w-3xl rounded-md border border-outline bg-surface p-8">
        <p className="font-semibold">Objet : {letter.subject}</p>
        <div className="mt-4 whitespace-pre-line leading-6">{letter.body}</div>
      </article>
      <div className="flex flex-wrap items-center gap-1 text-sm">
        <span className="text-muted">Preuves citées :</span>
        {letter.cited_evidence_ids.map((id) => <EvidenceChip key={id} id={id} />)}
      </div>
    </div>
  );
}
