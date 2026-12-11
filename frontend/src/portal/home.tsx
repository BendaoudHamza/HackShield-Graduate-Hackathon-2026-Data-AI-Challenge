"use client";

import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";

import type { IncidentType } from "./api";
import { LocaleProvider, useI18n } from "./i18n";
import { Timeline, type TrackFile } from "./later-files";
import { PHOTO_SLOTS } from "./step-photos";
import { buttonLook, CheckIcon, EventIcon, LanguageSwitch, Wordmark } from "./ui";

const TYPES: IncidentType[] = ["collision", "theft", "glass", "mechanical_failure"];

/** The home page, in the customer's language. */
export default function HomePage() {
  return (
    <LocaleProvider page="home">
      <Home />
    </LocaleProvider>
  );
}

/**
 * The home page: what VeriClaim does, in the order a customer needs it. The pictures are the portal's own
 * screens drawn small (the guided photo, a document read, the tracking timeline), not stock photos. The page has
 * no insurer code or data: the insurers' section only links to the insurer desk.
 */
function Home() {
  const { t } = useI18n();
  const h = t.home;
  return (
    <div className="min-h-screen bg-paper text-ink">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-[var(--radius-field)] focus:bg-surface focus:px-4 focus:py-2">
        {h.skip}
      </a>
      <header className="sticky top-0 z-20 border-b border-line bg-paper/90 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-[1200px] items-center justify-between gap-4 px-5 md:px-8">
          <Link href="/" aria-label="VeriClaim"><Wordmark /></Link>
          <nav aria-label={h.nav.menu} className="hidden items-center gap-7 text-[15px] font-medium text-ink-2 lg:flex">
            <a href="#how" className="hover:text-ink">{h.nav.how}</a>
            <a href="#types" className="hover:text-ink">{h.nav.types}</a>
            <Link href="/track" className="hover:text-ink">{h.nav.track}</Link>
            <a href="#insurers" className="hover:text-ink">{h.nav.insurers}</a>
          </nav>
          <div className="flex items-center gap-3">
            <LanguageSwitch />
            {/* On a phone the hero's button is enough: the header keeps room for the logo and the language. */}
            <span className="hidden sm:block">
              <Link href="/claim" className={`${buttonLook()} h-10 px-4 text-[15px]`}>{h.declare}</Link>
            </span>
          </div>
        </div>
      </header>

      <main id="main">
        {/* Hero: what it is, the two things a customer comes for, and the guided photo screen. */}
        <section className="mx-auto grid max-w-[1200px] items-center gap-12 px-5 pb-16 pt-12 md:px-8 lg:grid-cols-[1.1fr_0.9fr] lg:pb-24 lg:pt-20">
          <div>
            <p className="text-[13px] font-semibold uppercase tracking-[0.14em] text-ink-3">{h.eyebrow}</p>
            <h1 className="mt-3 font-serif text-[40px] font-semibold leading-[1.05] tracking-[-0.02em] text-ink sm:text-[48px] lg:text-[58px]">
              {h.title}
            </h1>
            <p className="mt-5 max-w-[560px] text-[17px] leading-relaxed text-ink-2">{h.sub}</p>
            <div className="mt-8 flex flex-col gap-3 sm:flex-row">
              <Link href="/claim" className={buttonLook()}>{h.declare} <span aria-hidden>→</span></Link>
              <Link href="/track" className={buttonLook("outline")}>{h.nav.track}</Link>
            </div>
            <ul className="mt-8 flex flex-wrap gap-2">
              {h.chips.map((c) => (
                <li key={c} className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-3 py-1 text-[13.5px] text-ink-2">
                  <CheckIcon className="h-3.5 w-3.5 text-ok" /> {c}
                </li>
              ))}
            </ul>
          </div>
          <PhoneScreen />
        </section>

        {/* What to have ready. */}
        <section aria-labelledby="ready-title" className="border-y border-line bg-surface">
          <div className="mx-auto max-w-[1200px] px-5 py-12 md:px-8">
            <h2 id="ready-title" className="text-[14px] font-semibold uppercase tracking-[0.12em] text-ink-3">{h.readyTitle}</h2>
            <ol className="mt-6 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
              {h.ready.map((r, i) => (
                <li key={r.title} className="flex gap-3">
                  <span aria-hidden className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-soft text-[14px] font-semibold text-brand tabular">{i + 1}</span>
                  <div>
                    <div className="text-[16px] font-semibold text-ink">{r.title}</div>
                    <p className="mt-0.5 text-[14.5px] leading-snug text-ink-3">{r.text}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* How it works: three features, text and the screen side by side, alternating. */}
        <section id="how" aria-labelledby="how-title" className="mx-auto max-w-[1200px] scroll-mt-20 px-5 py-16 md:px-8 lg:py-24">
          <h2 id="how-title" className="font-serif text-[34px] font-semibold tracking-[-0.02em] text-ink sm:text-[40px]">{h.howTitle}</h2>
          <div className="mt-12 space-y-16 lg:space-y-24">
            {h.features.map((f, i) => (
              <div key={f.title} className="grid items-center gap-8 lg:grid-cols-2 lg:gap-16">
                <div className={i % 2 ? "lg:order-2" : ""}>
                  <p className="text-[13px] font-semibold uppercase tracking-[0.14em] text-brand">{f.kicker}</p>
                  <h3 className="mt-2 font-serif text-[28px] font-semibold leading-tight tracking-[-0.02em] text-ink sm:text-[32px]">{f.title}</h3>
                  <ul className="mt-6 space-y-3.5">
                    {f.points.map((p) => (
                      <li key={p} className="flex gap-3 text-[16px] leading-normal text-ink-2">
                        <CheckIcon className="mt-1 h-4 w-4 shrink-0 text-ok" /> {p}
                      </li>
                    ))}
                  </ul>
                </div>
                <div className={i % 2 ? "lg:order-1" : ""}>
                  {i === 0 && <PhotoChecklistPicture />}
                  {i === 1 && <DocumentPicture />}
                  {i === 2 && <TimelinePicture />}
                </div>
              </div>
            ))}
          </div>
          <Link href="/claim" className={`${buttonLook()} mt-14`}>{h.start} <span aria-hidden>→</span></Link>
        </section>

        {/* The four kinds of claim. */}
        <section id="types" aria-labelledby="types-title" className="scroll-mt-20 border-t border-line bg-paper-2/60">
          <div className="mx-auto max-w-[1200px] px-5 py-16 md:px-8 lg:py-20">
            <h2 id="types-title" className="font-serif text-[34px] font-semibold tracking-[-0.02em] text-ink sm:text-[40px]">{h.typesTitle}</h2>
            <p className="mt-3 max-w-[620px] text-[16px] text-ink-2">{h.typesSub}</p>
            <ul className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {TYPES.map((type) => (
                <li key={type} className="rounded-[var(--radius-card)] border border-line bg-surface p-5">
                  <span aria-hidden className="flex h-11 w-11 items-center justify-center rounded-full bg-brand-soft text-brand"><EventIcon type={type} className="h-6 w-6" /></span>
                  <div className="mt-4 text-[17px] font-semibold text-ink">{t.events[type].label}</div>
                  <p className="mt-1 text-[14.5px] leading-snug text-ink-3">{t.events[type].hint}</p>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* For insurers: the dark closing band. */}
        <section id="insurers" aria-labelledby="insurers-title" className="scroll-mt-16 bg-brand text-white">
          <div className="mx-auto grid max-w-[1200px] items-center gap-10 px-5 py-16 md:px-8 lg:grid-cols-[1.2fr_0.8fr] lg:py-24">
            <div>
              <p className="text-[13px] font-semibold uppercase tracking-[0.14em] text-white/80">{h.insurersKicker}</p>
              <h2 id="insurers-title" className="mt-3 font-serif text-[34px] font-semibold leading-tight tracking-[-0.02em] sm:text-[40px]">{h.insurersTitle}</h2>
              <p className="mt-5 max-w-[620px] text-[16.5px] leading-relaxed text-white/90">{h.insurersText}</p>
              <div className="mt-8 flex flex-col gap-3 sm:flex-row">
                <Link href="/admin" className="inline-flex h-12 items-center justify-center gap-2 rounded-[var(--radius-field)] bg-white px-6 text-[16px] font-semibold text-brand transition hover:bg-white/90">
                  {h.insurersCta} <span aria-hidden>→</span>
                </Link>
                <Link href="/claim" className="inline-flex h-12 items-center justify-center rounded-[var(--radius-field)] border border-white/70 px-6 text-[16px] font-semibold text-white transition hover:bg-white/10">
                  {h.declare}
                </Link>
              </div>
            </div>
            <ul className="grid gap-2.5">
              {h.insurersChips.map((c) => (
                <li key={c} className="flex items-center gap-3 rounded-[var(--radius-field)] border border-white/20 bg-white/5 px-4 py-3 text-[15.5px]">
                  <CheckIcon className="h-4 w-4 shrink-0" /> {c}
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* Questions. */}
        <section aria-labelledby="faq-title" className="mx-auto max-w-[860px] px-5 py-16 md:px-8 lg:py-20">
          <h2 id="faq-title" className="font-serif text-[34px] font-semibold tracking-[-0.02em] text-ink">{h.faqTitle}</h2>
          <div className="mt-8 divide-y divide-line border-y border-line">
            {h.faq.map((f) => (
              <details key={f.q} className="group py-1">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-4 rounded-[var(--radius-field)] py-4 text-[17px] font-semibold text-ink">
                  {f.q}
                  <span aria-hidden className="text-[22px] leading-none text-ink-3 transition group-open:rotate-45">+</span>
                </summary>
                <p className="pb-5 pr-8 text-[16px] leading-relaxed text-ink-2">{f.a}</p>
              </details>
            ))}
          </div>
        </section>
      </main>

      <footer className="border-t border-line bg-surface">
        <div className="mx-auto flex max-w-[1200px] flex-col gap-6 px-5 py-10 md:flex-row md:items-start md:justify-between md:px-8">
          <div className="max-w-[460px]">
            <Wordmark />
            <p className="mt-3 text-[14px] leading-relaxed text-ink-3">{h.demo}</p>
            <p className="mt-2 text-[13px] text-ink-3">{h.photoCredit}</p>
          </div>
          <nav aria-label={h.nav.menu} className="flex flex-wrap gap-x-6 gap-y-2 text-[15px] font-medium text-ink-2">
            <Link href="/claim" className="hover:text-ink">{h.declare}</Link>
            <Link href="/track" className="hover:text-ink">{h.nav.track}</Link>
            <Link href="/admin" className="hover:text-ink">{h.nav.insurers}</Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}

/** A small picture of a portal screen: hidden from screen readers, the text next to it says the same. */
function Picture({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div aria-hidden className={`pointer-events-none select-none ${className}`}>{children}</div>;
}

/** The hero's photo (public/photos). See the footer for its credit. */
const WHOLE_CAR_PHOTO = "/photos/whole-car.jpg";

/** The guided photo screen, in a phone. The page's one shadow. */
function PhoneScreen() {
  const { t } = useI18n();
  const slot = PHOTO_SLOTS[1];
  return (
    <Picture className="mx-auto w-full max-w-[360px]">
      <div className="rounded-[36px] border border-line-2/50 bg-surface p-3 shadow-[0_24px_60px_-28px_rgb(17_26_74/0.35)]">
        <div className="rounded-[28px] border border-line bg-paper px-4 pb-5 pt-6">
          <div className="flex items-center justify-between text-[11px] font-semibold text-ink-3">
            <span>{t.home.mockStep}</span>
            <span className="rounded-full bg-notice px-2 py-0.5 text-ink">{t.savedShort}</span>
          </div>
          <div className="mt-2 grid grid-cols-6 gap-1">
            {[0, 1, 2, 3, 4, 5].map((i) => <span key={i} className={`h-1 rounded-full ${i < 2 ? "bg-ok" : i === 2 ? "bg-brand" : "bg-line-2"}`} />)}
          </div>
          <div className="mt-4 grid grid-cols-3 gap-1.5">
            {PHOTO_SLOTS.map((s, i) => (
              <span key={s} className={`flex items-center gap-1 rounded-[6px] border px-1.5 py-1 text-[10.5px] font-medium ${i === 1 ? "border-brand bg-brand-soft" : "border-line bg-surface"}`}>
                <span className={`flex h-3.5 w-3.5 items-center justify-center rounded-full ${i === 0 ? "bg-ok text-white" : i === 1 ? "bg-brand text-white" : "border border-line-2"}`}>
                  {i === 0 && <CheckIcon className="h-2.5 w-2.5" />}
                </span>
                {t.photoShort[s]}
              </span>
            ))}
          </div>
          <div className="mt-4 text-[14px] font-semibold leading-snug text-ink">{t.photoOf(2, 3, t.photoSlots[slot].title)}</div>
          {/* The photo just taken and accepted (the framing outline shows only while the camera is open). */}
          <div className="relative mt-3 aspect-[4/3] overflow-hidden rounded-[10px] bg-[#2b3442]">
            <Image src={WHOLE_CAR_PHOTO} alt="" fill priority sizes="320px" className="object-cover" />
          </div>
          <div className="mt-3 flex items-center gap-1.5 text-[12px] font-medium text-ok">
            <CheckIcon className="h-3 w-3" /> {t.notes.car_found}
          </div>
          <div className="mt-4 flex h-9 items-center justify-center rounded-[8px] bg-brand text-[13px] font-semibold text-white">
            {t.nextPhoto} →
          </div>
        </div>
      </div>
    </Picture>
  );
}

/** The photo checklist with the instant check's warning. */
function PhotoChecklistPicture() {
  const { t } = useI18n();
  return (
    <Picture className="rounded-[var(--radius-sheet)] border border-line bg-surface p-6">
      <div className="text-[13px] font-semibold text-ink-3">{t.photoList}</div>
      <ul className="mt-3 space-y-2.5">
        {PHOTO_SLOTS.map((s, i) => (
          <li key={s} className={`flex items-center gap-3 rounded-[var(--radius-field)] border px-3.5 py-3 ${i === 2 ? "border-attention/50 bg-warn-soft" : "border-line"}`}>
            <span className={`flex h-6 w-6 items-center justify-center rounded-full text-[12px] font-bold text-white ${i === 2 ? "bg-attention" : "bg-ok"}`}>
              {i === 2 ? "!" : <CheckIcon className="h-3.5 w-3.5" />}
            </span>
            <span className="min-w-0">
              <span className="block text-[15px] font-semibold text-ink">{t.photoSlots[s].title}</span>
              {i === 2 && <span className="block text-[13.5px] text-warn">{t.notes.too_dark}</span>}
            </span>
            {i === 2 && <span className="ml-auto shrink-0 rounded-[var(--radius-field)] border border-brand px-2.5 py-1 text-[12.5px] font-semibold text-brand">{t.retakePhoto}</span>}
          </li>
        ))}
      </ul>
    </Picture>
  );
}

/** A repair estimate, read as it is added. */
function DocumentPicture() {
  const { t, money, day } = useI18n();
  return (
    <Picture className="rounded-[var(--radius-sheet)] border border-line bg-surface p-6">
      <div className="flex items-center gap-4 rounded-[var(--radius-field)] border border-line px-4 py-4">
        <span className="flex h-12 w-10 shrink-0 items-center justify-center rounded-[4px] border border-line-2 bg-paper text-[10px] font-bold text-ink-3">PDF</span>
        <div className="min-w-0">
          <div className="text-[15px] font-semibold text-ink">{t.docRows.repair_estimate.title}</div>
          <div className="text-[13px] text-ink-3">garage-estimate.pdf</div>
          <div className="mt-1 flex items-center gap-1.5 text-[13.5px] font-medium text-ok">
            <CheckIcon className="h-3.5 w-3.5 shrink-0" /> {t.notes.read(money(1850), day("2026-11-18"), [])}
          </div>
        </div>
      </div>
      <div className="mt-4 rounded-[var(--radius-field)] border border-line px-4 py-3">
        <div className="text-[13px] font-semibold text-ink">{t.amountLabel}</div>
        <div className="mt-1 text-[18px] font-semibold text-ink tabular">{money(1850)}</div>
      </div>
    </Picture>
  );
}

/** The tracking timeline of a claim being checked. */
const SAMPLE_TRACK = { stage: "reviewing", by_person: false, expert: null, expert_assigned: false, outcome: null, amount_eur: null } as const;

function TimelinePicture() {
  const files: TrackFile[] = [...PHOTO_SLOTS, "repair_estimate"].map((slot) => ({ slot, name: slot, readable: true, note: null }));
  return <Picture><Timeline track={SAMPLE_TRACK} files={files} /></Picture>;
}
