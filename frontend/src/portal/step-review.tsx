"use client";

import type { ReactNode } from "react";

import type { CheckedFile } from "./files";
import { useI18n } from "./i18n";
import { ROWS, parseAmount, type DocSlot } from "./step-documents";
import { photoRejected, PHOTO_SLOTS, type PhotoSlot } from "./step-photos";
import type { PolicyFields } from "./step-policy";
import type { VoiceNote } from "./step-story";
import { CheckIcon } from "./ui";

/** One part of the summary, with an Edit link to its screen. */
function Section({ name, title, step, onEdit, children }: { name: string; title: string; step: number; onEdit: (n: number) => void; children: ReactNode }) {
  const { t } = useI18n();
  return (
    <section className="rounded-[var(--radius-sheet)] border border-line bg-surface px-6 py-5 sm:px-8 sm:py-6" aria-labelledby={`review-${name}`}>
      <div className="flex items-baseline justify-between gap-3">
        <h2 id={`review-${name}`} className="text-[16.5px] font-semibold text-ink">{title}</h2>
        <button type="button" onClick={() => onEdit(step)} aria-label={t.editSection(title)}
                className="text-[14.5px] font-semibold text-brand underline decoration-brand/30 underline-offset-4 hover:decoration-brand">
          {t.edit}
        </button>
      </div>
      <div className="mt-3 text-[15px] text-ink-2">{children}</div>
    </section>
  );
}

/** A label and its value, on one line on a wide screen. */
function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-0.5 py-1.5 sm:grid-cols-[180px_1fr] sm:gap-4">
      <dt className="text-[14px] text-ink-3">{label}</dt>
      <dd className="min-w-0 break-words text-ink">{children}</dd>
    </div>
  );
}

const seconds = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** Screen 5, 'Check your claim': every answer once more, each part with an Edit link. Send is in the footer. */
export function ReviewStep({ policy, description, voice, photos, docs, amount, onEdit }: {
  policy: PolicyFields;
  description: string;
  voice: VoiceNote | null;
  photos: Partial<Record<PhotoSlot, CheckedFile>>;
  docs: Partial<Record<DocSlot, CheckedFile>>;
  amount: string;
  onEdit: (step: number) => void;
}) {
  const { t, longDay, money, note } = useI18n();
  const added = PHOTO_SLOTS.filter((s) => photos[s]);
  const documents = ROWS.filter((s) => docs[s]);
  const value = parseAmount(amount);

  return (
    <div className="space-y-4">
      <Section name="policy" title={t.reviewPolicy} step={0} onEdit={onEdit}>
        <dl>
          <Row label={t.policyNumber}><span className="font-medium tracking-wide">{policy.policyId}</span></Row>
          <Row label={t.incidentDate}>{policy.date ? longDay(policy.date) : "—"}</Row>
          <Row label={t.place}>{policy.place || "—"}</Row>
          <Row label={t.eventQuestion}>{policy.type ? t.events[policy.type].label : "—"}</Row>
        </dl>
      </Section>

      <Section name="story" title={t.reviewStory} step={1} onEdit={onEdit}>
        {description.trim() && <p className="whitespace-pre-line text-ink">{description.trim()}</p>}
        {voice && <p className={description.trim() ? "mt-2" : ""}>{t.voiceAttached(seconds(voice.seconds))}</p>}
      </Section>

      <Section name="photos" title={t.reviewPhotos} step={2} onEdit={onEdit}>
        {added.length === 0 ? <p>{t.noPhotos}</p> : (
          <ul className="grid grid-cols-3 gap-3">
            {added.map((slot) => {
              const item = photos[slot]!;
              const bad = photoRejected(item);
              return (
                <li key={slot} className="min-w-0">
                  {item.previewUrl && (
                    // eslint-disable-next-line @next/next/no-img-element -- local preview of the customer's own file
                    <img src={item.previewUrl} alt={t.photoSlots[slot].title}
                         className={`aspect-[3/2] w-full rounded-[var(--radius-field)] border object-cover ${bad ? "border-warn opacity-70" : "border-line"}`} />
                  )}
                  <div className="mt-1.5 text-[13.5px] font-semibold text-ink">{t.photoSlots[slot].title}</div>
                  <div className={`text-[13px] ${bad ? "font-medium text-warn" : "text-ok"}`}>
                    {bad ? t.needsRetake : <span className="inline-flex items-center gap-1"><CheckIcon className="h-3 w-3" /> {t.photoOk}</span>}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </Section>

      <Section name="documents" title={t.reviewDocuments} step={3} onEdit={onEdit}>
        <dl>
          {documents.length === 0 && <Row label={t.docRows.repair_estimate.title}>{t.noDocuments}</Row>}
          {documents.map((slot) => {
            const item = docs[slot]!;
            const low = item.check?.quality === "low";
            return (
              <Row key={slot} label={t.docRows[slot].title}>
                <span className="break-all">{item.file.name}</span>
                {item.check && <span className={`block text-[13.5px] ${low ? "font-medium text-warn" : "text-ink-3"}`}>{note(item.check)}</span>}
              </Row>
            );
          })}
          <Row label={t.amountLabel}><span className="font-semibold tabular">{value > 0 ? money(value) : "—"}</span></Row>
        </dl>
      </Section>

      <Section name="contact" title={t.reviewContact} step={0} onEdit={onEdit}>
        <dl>
          <Row label={t.email}>{policy.email}</Row>
          <Row label={t.phone}>{policy.phone || "—"}</Row>
        </dl>
      </Section>

      <p className="text-[14px] text-ink-3">{t.reviewConsent}</p>
    </div>
  );
}
