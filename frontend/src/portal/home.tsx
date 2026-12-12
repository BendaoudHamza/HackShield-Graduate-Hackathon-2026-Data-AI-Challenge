"use client";

import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";

import type { IncidentType } from "./api";
import { LocaleProvider, useI18n } from "./i18n";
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

/** The page's one width and side gutter. */
const WRAP = "mx-auto w-full max-w-[1160px] px-5 md:px-8";
/** Section titles: the serif at its lighter weight. */
const TITLE = "font-serif text-[32px] font-medium leading-[1.12] tracking-[-0.02em] text-ink sm:text-[38px]";

/**
 * The home page: what VeriClaim does, in the order a customer needs it. The pictures are the portal's own
 * screens drawn small (the guided photo, a document read, the tracking timeline), not stock photos. The page has
 * no insurer code or data: the insurers' section only links to the insurer desk.
 *
 * Calm on purpose: one paper background, soft tinted panels instead of borders and bands, the serif at its lighter
 * weight, plain sentence-case labels, and check marks only where they mean "checked".
 */
function Home() {
  const { t } = useI18n();
  const h = t.home;
  return (
    <div className="min-h-screen bg-paper text-ink">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-[var(--radius-field)] focus:bg-surface focus:px-4 focus:py-2">
        {h.skip}
      </a>
      <header className="sticky top-0 z-20 bg-paper/85 backdrop-blur-md">
        <div className={`${WRAP} flex h-16 items-center justify-between gap-4`}>
          <Link href="/" aria-label="VeriClaim"><Wordmark /></Link>
          {/* From 1280 px only: the French links need the room, and the hero's buttons lead to the same pages. */}
          <nav aria-label={h.nav.menu} className="hidden items-center gap-7 whitespace-nowrap text-[15px] text-ink-3 xl:flex">
            <a href="#how" className="transition hover:text-ink">{h.nav.how}</a>
            <a href="#types" className="transition hover:text-ink">{h.nav.types}</a>
            <Link href="/track" className="transition hover:text-ink">{h.nav.track}</Link>
            <a href="#insurers" className="transition hover:text-ink">{h.nav.insurers}</a>
          </nav>
          <div className="flex items-center gap-3">
            <LanguageSwitch />
            {/* On a phone the hero's button is enough: the header keeps room for the logo and the language. */}
            <span className="hidden sm:block">
              <Link href="/claim" className={`${buttonLook()} h-10 whitespace-nowrap px-4 text-[15px]`}>{h.declare}</Link>
            </span>
          </div>
        </div>
      </header>

      <main id="main">
        {/* Hero: what it is, the two things a customer comes for, and the guided photo screen. */}
        <section className={`${WRAP} grid items-center gap-14 pb-20 pt-14 lg:grid-cols-[1.05fr_0.95fr] lg:gap-20 lg:pb-28 lg:pt-24`}>
          <div>
            <p className="text-[15px] text-ink-3">{h.eyebrow}</p>
            <h1 className="mt-4 max-w-[13ch] text-balance font-serif text-[42px] font-medium leading-[1.04] tracking-[-0.025em] text-ink sm:text-[52px] lg:text-[60px]">
              {h.title}
            </h1>
            <p className="mt-6 max-w-[500px] text-[18px] leading-[1.6] text-ink-2">{h.sub}</p>
            <div className="mt-9 flex flex-col gap-3 sm:flex-row">
              <Link href="/claim" className={buttonLook()}>{h.declare} <span aria-hidden>→</span></Link>
              <Link href="/track" className={buttonLook("secondary")}>{h.nav.track}</Link>
            </div>
            <ul className="mt-9 flex flex-wrap gap-x-4 gap-y-2 text-[14px] text-ink-3">
              {h.chips.map((c) => (
                <li key={c} className="flex items-center gap-2">
                  <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-ok" /> {c}
                </li>
              ))}
            </ul>
          </div>
          <PhoneScreen />
        </section>

        {/* What to have ready: one soft panel. */}
        <section aria-labelledby="ready-title" className={WRAP}>
          <div className="rounded-[var(--radius-sheet)] bg-surface px-6 py-8 sm:px-10 sm:py-10">
            <h2 id="ready-title" className="text-[17px] font-semibold text-ink">{h.readyTitle}</h2>
            <ol className="mt-6 grid gap-x-8 gap-y-6 sm:grid-cols-2 lg:grid-cols-4">
              {h.ready.map((r, i) => (
                <li key={r.title} className="flex gap-3.5">
                  <span aria-hidden className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-soft text-[14px] font-semibold text-brand tabular">{i + 1}</span>
                  <div>
                    <div className="text-[16px] font-medium text-ink">{r.title}</div>
                    <p className="mt-1 text-[14.5px] leading-snug text-ink-3">{r.text}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* How it works: three steps side by side, each with its screen drawn small. */}
        <section id="how" aria-labelledby="how-title" className={`${WRAP} scroll-mt-20 py-20 lg:py-28`}>
          <h2 id="how-title" className={TITLE}>{h.howTitle}</h2>
          {/* On a computer each step spans four rows of one grid (picture, label, title, points), so the three
              pictures share one height and the titles line up. */}
          <ol className="mt-12 grid gap-12 lg:grid-cols-3 lg:gap-x-8 lg:gap-y-0">
            {h.features.map((f, i) => (
              <li key={f.title} className="flex flex-col lg:row-span-4 lg:grid lg:grid-rows-subgrid">
                <div className="flex items-center rounded-[var(--radius-sheet)] bg-paper-2 p-4 sm:p-6 lg:p-5">
                  <div className="mx-auto w-full max-w-[420px]">
                    {i === 0 && <PhotoChecklistPicture />}
                    {i === 1 && <DocumentPicture />}
                    {i === 2 && <TimelinePicture />}
                  </div>
                </div>
                <p className="mt-7 text-[14.5px] text-ink-3"><span className="tabular">{i + 1}</span> · {f.kicker}</p>
                <h3 className="mt-1.5 font-serif text-[24px] font-medium leading-snug tracking-[-0.015em] text-ink">{f.title}</h3>
                <ul className="mt-4 space-y-2.5">
                  {f.points.map((p) => (
                    <li key={p} className="flex gap-3 text-[15.5px] leading-relaxed text-ink-2">
                      <span aria-hidden className="mt-[11px] h-1 w-1 shrink-0 rounded-full bg-ink-4" /> {p}
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ol>
          <Link href="/claim" className={`${buttonLook()} mt-14`}>{h.start} <span aria-hidden>→</span></Link>
        </section>

        {/* The four kinds of claim, in one panel. */}
        <section id="types" aria-labelledby="types-title" className={`${WRAP} scroll-mt-20`}>
          <h2 id="types-title" className={TITLE}>{h.typesTitle}</h2>
          <p className="mt-4 max-w-[560px] text-[17px] leading-relaxed text-ink-2">{h.typesSub}</p>
          <ul className="mt-10 grid grid-cols-2 gap-x-6 gap-y-8 rounded-[var(--radius-sheet)] bg-surface px-6 py-8 sm:gap-x-8 sm:px-10 sm:py-10 lg:grid-cols-4">
            {TYPES.map((type) => (
              <li key={type}>
                <span aria-hidden className="flex h-10 w-10 items-center justify-center rounded-[12px] bg-brand-soft text-brand"><EventIcon type={type} className="h-5 w-5" /></span>
                <div className="mt-4 text-[16.5px] font-medium text-ink">{t.events[type].label}</div>
                <p className="mt-1 text-[14.5px] leading-snug text-ink-3">{t.events[type].hint}</p>
              </li>
            ))}
          </ul>
        </section>

        {/* For insurers: a soft navy-tinted panel, the page's one coloured block. */}
        <section id="insurers" aria-labelledby="insurers-title" className={`${WRAP} scroll-mt-20 pt-20 lg:pt-28`}>
          <div className="grid gap-10 rounded-[32px] bg-brand-soft px-6 py-12 sm:px-12 lg:grid-cols-[1.25fr_0.75fr] lg:items-center lg:gap-16 lg:py-16">
            <div>
              <p className="text-[15px] text-ink-3">{h.insurersKicker}</p>
              <h2 id="insurers-title" className={`mt-3 ${TITLE}`}>{h.insurersTitle}</h2>
              <p className="mt-5 max-w-[580px] text-[17px] leading-relaxed text-ink-2">{h.insurersText}</p>
              <div className="mt-8 flex flex-col gap-3 sm:flex-row">
                <Link href="/admin" className={buttonLook()}>{h.insurersCta} <span aria-hidden>→</span></Link>
                <Link href="/claim" className={buttonLook("secondary")}>{h.declare}</Link>
              </div>
            </div>
            <ul className="space-y-3.5">
              {h.insurersChips.map((c) => (
                <li key={c} className="flex items-center gap-3 text-[16px] text-ink-2">
                  <span aria-hidden className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-surface text-brand">
                    <CheckIcon className="h-3.5 w-3.5" />
                  </span>
                  {c}
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* Questions, in one panel. */}
        <section aria-labelledby="faq-title" className="mx-auto w-full max-w-[820px] px-5 py-20 md:px-8 lg:py-28">
          <h2 id="faq-title" className={TITLE}>{h.faqTitle}</h2>
          <div className="mt-8 divide-y divide-line rounded-[var(--radius-sheet)] bg-surface px-6 sm:px-8">
            {h.faq.map((f) => (
              <details key={f.q} className="group">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-4 py-5 text-[17px] font-medium text-ink">
                  {f.q}
                  <span aria-hidden className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-paper-2 text-[18px] leading-none text-ink-3 transition group-open:rotate-45">+</span>
                </summary>
                <p className="-mt-1 pb-5 pr-10 text-[16px] leading-relaxed text-ink-2">{f.a}</p>
              </details>
            ))}
          </div>
        </section>
      </main>

      <footer className="border-t border-line/70">
        <div className={`${WRAP} flex flex-col gap-6 py-10 md:flex-row md:items-start md:justify-between`}>
          <div className="max-w-[460px]">
            <Wordmark />
            <p className="mt-3 text-[14px] leading-relaxed text-ink-3">{h.demo}</p>
            <p className="mt-2 text-[13px] text-ink-3">{h.photoCredit}</p>
          </div>
          <nav aria-label={h.nav.menu} className="flex flex-wrap gap-x-6 gap-y-2 text-[15px] text-ink-3">
            <Link href="/claim" className="transition hover:text-ink">{h.declare}</Link>
            <Link href="/track" className="transition hover:text-ink">{h.nav.track}</Link>
            <Link href="/admin" className="transition hover:text-ink">{h.nav.insurers}</Link>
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

/** The guided photo screen, in a phone, on a soft panel. The page's one shadow. */
function PhoneScreen() {
  const { t } = useI18n();
  const slot = PHOTO_SLOTS[1];
  return (
    <Picture className="flex justify-center rounded-[32px] bg-brand-soft px-6 py-10 sm:py-12">
      <div className="w-full max-w-[340px] rounded-[36px] bg-surface p-3 shadow-[0_30px_60px_-32px_rgb(17_26_74/0.3)]">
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
    <Picture className="rounded-[20px] bg-surface p-5">
      <div className="text-[13px] font-semibold text-ink-3">{t.photoList}</div>
      <ul className="mt-3 space-y-2.5">
        {PHOTO_SLOTS.map((s, i) => (
          <li key={s} className={`flex items-start gap-3 rounded-[var(--radius-field)] border px-3.5 py-3 ${i === 2 ? "border-attention/50 bg-warn-soft" : "border-line"}`}>
            <span className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[12px] font-bold text-white ${i === 2 ? "bg-attention" : "bg-ok"}`}>
              {i === 2 ? "!" : <CheckIcon className="h-3.5 w-3.5" />}
            </span>
            <span className="min-w-0">
              <span className="block text-[15px] font-semibold text-ink">{t.photoSlots[s].title}</span>
              {i === 2 && <span className="block text-[13.5px] text-warn">{t.notes.too_dark}</span>}
              {i === 2 && <span className="mt-2 inline-block rounded-[var(--radius-field)] border border-brand px-2.5 py-1 text-[12.5px] font-semibold text-brand">{t.retakePhoto}</span>}
            </span>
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
    <Picture className="rounded-[20px] bg-surface p-5">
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

/**
 * 'Track my claim' drawn small: the timeline's four stages with the same words, the claim being checked. Shorter
 * than the page's own timeline (later-files.tsx): only the stages reached say more than their name.
 */
function TimelinePicture() {
  const { t } = useI18n();
  const steps = [
    { title: t.timelineReceived, text: t.filesOk(4), state: "done" },
    { title: t.timelineChecking, text: t.timelineCheckingText, state: "active" },
    { title: t.timelineExpert, text: null, state: "todo" },
    { title: t.timelineDecision, text: null, state: "todo" },
  ] as const;
  return (
    <Picture className="rounded-[20px] bg-surface p-5">
      <ol>
        {steps.map((s, i) => (
          <li key={s.title} className="relative flex gap-3 pb-5 last:pb-0">
            {i < steps.length - 1 && <span className={`absolute bottom-0.5 left-[11px] top-7 w-px ${s.state === "done" ? "bg-ok" : "bg-line"}`} />}
            <span className={`relative flex h-6 w-6 shrink-0 items-center justify-center rounded-full ${
              s.state === "done" ? "bg-ok text-white" : s.state === "active" ? "border-2 border-brand bg-surface" : "border border-line-2 bg-surface"}`}>
              {s.state === "done" && <CheckIcon className="h-3.5 w-3.5" />}
              {s.state === "active" && <span className="h-2 w-2 rounded-full bg-brand" />}
            </span>
            <span className="min-w-0 pt-0.5">
              <span className={`block text-[15px] font-semibold ${s.state === "todo" ? "text-ink-3" : "text-ink"}`}>{s.title}</span>
              {s.text && <span className="mt-0.5 block text-[13.5px] leading-snug text-ink-3">{s.text}</span>}
            </span>
          </li>
        ))}
      </ol>
    </Picture>
  );
}
