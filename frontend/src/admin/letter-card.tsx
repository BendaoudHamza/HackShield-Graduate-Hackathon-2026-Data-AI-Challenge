"use client";

import { useEffect, useState } from "react";

import { getLetters, signLetter, type Letter } from "./api";
import { type Role } from "./role";
import { Badge, Card, moment, money } from "./ui";

/**
 * The letter that tells the customer the decision (backend letter.py). An automatic acceptance is sent by the
 * system; a refusal and every decision a person settled wait here as a draft until a claims handler reads and signs
 * it. Signing sends it (through the email outbox) and shows it on 'Track my claim'; a signed letter never changes.
 * `version` changes when the decision or its reviews change, so the card reads the letters again.
 */
export function LetterCard({ claimId, role, version, onSigned }: {
  claimId: string;
  role: Role | null;
  version: string;
  onSigned: () => void;
}) {
  const [letters, setLetters] = useState<Letter[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [signing, setSigning] = useState(false);
  const [round, setRound] = useState(0);

  useEffect(() => {
    let current = true;
    getLetters(claimId)
      .then((rows) => current && setLetters(rows))
      .catch((e: Error) => current && setError(e.message));
    return () => { current = false; };
  }, [claimId, version, round]);

  if (letters === null) return error ? <Card title="Letter to the customer"><p className="text-[14.5px] text-danger">{error}</p></Card> : null;
  const shown = letters.find((l) => l.current) ?? letters[0];
  if (!shown) {
    return (
      <Card title="Letter to the customer" sub="Written once the decision is settled">
        <p className="text-[14.5px] text-ink-2">No letter yet: a person still has to settle this claim.</p>
      </Card>
    );
  }
  const older = letters.filter((l) => l !== shown);
  const canSign = role === "claims_handler" && shown.status === "draft" && shown.current;

  async function sign() {
    setSigning(true);
    setError(null);
    try {
      await signLetter(claimId, shown.letter_id);
      setRound((r) => r + 1);
      onSigned();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The letter was not signed.");
    } finally {
      setSigning(false);
    }
  }

  const status = shown.status === "draft" ? <Badge tone="amber">Draft, not sent</Badge>
    : <Badge tone="green">{shown.signed_by ? `Signed by ${shown.signed_by}` : "Sent automatically"}</Badge>;
  const sent = shown.status === "signed"
    ? `${moment(shown.signed_at)} · ${shown.to_address ? `${shown.email_sent ? "emailed" : "in the outbox"} to ${shown.to_address}` : "no email address: shown on Track my claim only"}`
    : shown.current ? "Read it, then sign it: it goes to the customer as written." : "An older outcome: the claim was decided or reviewed again.";
  return (
    <Card title="Letter to the customer"
          sub={`${shown.outcome === "covered" ? `Accepted${shown.amount_eur != null ? `, ${money(shown.amount_eur)}` : ""}` : "Not covered"} · ${shown.locale === "fr" ? "French" : "English"}`}
          actions={status}>
      <p className="text-[14px] text-ink-3">{sent}</p>
      <div className="mt-3 rounded-[var(--radius-field)] border border-line bg-paper px-4 py-3">
        <p className="text-[15px] font-semibold text-ink">{shown.subject}</p>
        <div className="mt-2 max-h-[420px] overflow-y-auto whitespace-pre-wrap break-words text-[14.5px] leading-relaxed text-ink-2">{shown.body}</div>
      </div>
      <p className="mt-2 text-[13px] text-ink-3">
        Built from {shown.citations.length} cited records and clauses{shown.contract_version != null ? ` (general conditions, version ${shown.contract_version})` : ""}.
      </p>
      {canSign && (
        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-line pt-4">
          <button type="button" disabled={signing} onClick={() => void sign()}
                  className="h-10 rounded-[var(--radius-field)] bg-brand px-4 text-[14.5px] font-semibold text-white transition hover:bg-brand-hover disabled:opacity-60">
            {signing ? "Signing…" : "Sign and send"}
          </button>
          <span className="text-[13.5px] text-ink-3">Your name goes under the letter.</span>
        </div>
      )}
      {shown.status === "draft" && shown.current && role !== "claims_handler" && (
        <p className="mt-3 text-[14px] text-ink-2">A claims handler signs this letter.</p>
      )}
      {error && <p role="alert" className="mt-3 text-[14px] text-danger">{error}</p>}
      {older.length > 0 && (
        <details className="mt-4 border-t border-line pt-3">
          <summary className="cursor-pointer text-[14px] font-semibold text-ink-2">Earlier letters ({older.length})</summary>
          <ul className="mt-2 space-y-2">
            {older.map((l) => (
              <li key={l.letter_id} className="text-[14px] text-ink-2">
                {l.subject} · {l.status === "draft" ? "draft" : `sent ${moment(l.signed_at)}`}
              </li>
            ))}
          </ul>
        </details>
      )}
    </Card>
  );
}
