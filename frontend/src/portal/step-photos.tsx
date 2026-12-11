"use client";

import { useEffect, useRef, useState, type DragEvent, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { createPortal } from "react-dom";

import { uploadState, type CheckedFile } from "./files";
import { useI18n } from "./i18n";
import { CheckIcon, Notice, Spinner, UploadBar } from "./ui";

export type PhotoSlot = "damage_closeup" | "whole_car" | "number_plate";

/** The 3 guided photos, in the order shown. Their titles and hints are in i18n.tsx. */
export const PHOTO_SLOTS: PhotoSlot[] = ["damage_closeup", "whole_car", "number_plate"];

/**
 * A photo to take again: the instant check (dark, small, blurry) or the server (no car, no plate...) said so.
 * A check that could not run is not a reason: the customer is never blocked by it.
 */
export const photoRejected = (item: CheckedFile | undefined) => item?.check?.quality === "low" || !!item?.quality;

/** A phone or tablet whose browser can film: the live camera with the framing outline. */
function liveCameraAvailable() {
  return typeof window !== "undefined" && window.isSecureContext && !!navigator.mediaDevices?.getUserMedia
    && window.matchMedia("(pointer: coarse)").matches;
}

/**
 * How to frame each photo, drawn over the live camera and as the example before a photo is taken. `light`: white
 * lines for over the camera picture; otherwise the page's ink.
 */
export function FrameOverlay({ slot, light = false, className = "" }: { slot: PhotoSlot; light?: boolean; className?: string }) {
  const line = light ? "#ffffff" : "var(--color-ink-3)";
  const accent = light ? "#ffffff" : "var(--color-brand)";
  const corners = (x1: number, y1: number, x2: number, y2: number, l = 10) => (
    <path d={`M${x1} ${y1 + l}V${y1}h${l}M${x2 - l} ${y1}h${l}v${l}M${x2} ${y2 - l}v${l}h-${l}M${x1 + l} ${y2}h-${l}v-${l}`}
          stroke={accent} strokeWidth={2.5} fill="none" strokeLinecap="round" strokeLinejoin="round" />
  );
  return (
    <svg viewBox="0 0 160 120" className={className} aria-hidden style={light ? { filter: "drop-shadow(0 0 2px rgb(0 0 0 / 0.7))" } : undefined}>
      {slot === "whole_car" && (
        <g fill="none" stroke={line} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" strokeDasharray={light ? "5 4" : undefined}>
          <path d="M31 86H14V75c0-5 3-8 8-9l19-5 14-16c3-4 7-6 12-6h33c6 0 10 2 13 6l12 15 19 4c6 1 9 5 9 11v11h-17M107 86H57" />
          <path d="M60 60l7-13h17v13zM90 47h14l9 13H90z" />
          <circle cx="44" cy="86" r="12" />
          <circle cx="120" cy="86" r="12" />
        </g>
      )}
      {slot === "damage_closeup" && (
        <g fill="none" strokeLinecap="round" strokeLinejoin="round">
          {corners(30, 18, 130, 102, 14)}
          <path d="m58 58 12 10 7-9 11 13 9-7 9 9" stroke={light ? "#ffffff" : "var(--color-danger)"} strokeWidth={2.5} />
          <circle cx="80" cy="62" r="28" stroke={line} strokeWidth={1.5} strokeDasharray="3 4" />
        </g>
      )}
      {slot === "number_plate" && (
        <g fill="none">
          {corners(22, 38, 138, 82, 10)}
          <rect x="34" y="48" width="92" height="24" rx="3" stroke={line} strokeWidth={2} />
          <rect x="34" y="48" width="12" height="24" rx="3" fill={accent} opacity={light ? 0.6 : 0.85} />
          <g fill={line}>{[54, 64, 74, 90, 100, 110].map((x) => <rect key={x} x={x} y="55" width="6" height="10" rx="1.2" />)}</g>
        </g>
      )}
    </svg>
  );
}

/** The live camera, full screen, with the framing outline over it. Calls `onFail` when the camera cannot start. */
function CameraCapture({ slot, label, onCapture, onClose, onFail }: {
  slot: PhotoSlot; label: string; onCapture: (file: File) => void; onClose: () => void; onFail: () => void;
}) {
  const { t } = useI18n();
  const video = useRef<HTMLVideoElement>(null);
  const shutter = useRef<HTMLButtonElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const [ready, setReady] = useState(false);
  // The parent passes new functions on every render: the camera must not restart for that.
  const callbacks = useRef({ onClose, onFail });
  useEffect(() => {
    callbacks.current = { onClose, onFail };
  });

  useEffect(() => {
    let stream: MediaStream | null = null;
    let stopped = false;
    navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1440 } }, audio: false })
      .then((s) => {
        if (stopped) return s.getTracks().forEach((track) => track.stop());
        stream = s;
        if (video.current) video.current.srcObject = s;
        setReady(true);
      })
      .catch(() => !stopped && callbacks.current.onFail());
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && callbacks.current.onClose();
    window.addEventListener("keydown", onKey);
    cancel.current?.focus();
    return () => {
      stopped = true;
      stream?.getTracks().forEach((track) => track.stop());
      window.removeEventListener("keydown", onKey);
    };
  }, []);

  // The shutter takes the focus once it can be used.
  useEffect(() => {
    if (ready) shutter.current?.focus();
  }, [ready]);

  /** Keep Tab inside the camera: between Cancel and the shutter. */
  function trap(e: ReactKeyboardEvent) {
    if (e.key !== "Tab") return;
    e.preventDefault();
    (document.activeElement === cancel.current && ready ? shutter : cancel).current?.focus();
  }

  function take() {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = v.videoWidth;
    canvas.height = v.videoHeight;
    canvas.getContext("2d")?.drawImage(v, 0, 0);
    canvas.toBlob((blob) => blob && onCapture(new File([blob], `${slot}.jpg`, { type: "image/jpeg" })), "image/jpeg", 0.92);
  }

  // On the page's body, and as tall as the part of the screen really visible (dvh): the browser's own bars
  // must not hide the shutter.
  return createPortal(
    <div role="dialog" aria-modal="true" aria-labelledby="camera-title" onKeyDown={trap}
         className="fixed inset-x-0 top-0 z-50 flex h-dvh flex-col bg-black text-white">
      <div className="z-10 bg-black/60 px-5 pb-3 pt-[max(12px,env(safe-area-inset-top))]">
        <h2 id="camera-title" className="text-[17px] font-semibold">{label}</h2>
        <p className="mt-0.5 text-[14px] text-white/85">
          {t.photoSlots[slot].hint}{slot === "whole_car" ? ` ${t.turnPhone}` : ""}
        </p>
      </div>
      <div className="relative flex-1 overflow-hidden">
        <video ref={video} autoPlay playsInline muted className="absolute inset-0 h-full w-full object-cover" />
        <FrameOverlay slot={slot} light className="pointer-events-none absolute inset-0 m-auto h-full max-h-[80%] w-[88%]" />
        {!ready && <p role="status" className="absolute inset-0 flex items-center justify-center gap-2 text-[15px]"><Spinner className="h-4 w-4" /> {t.cameraStarting}</p>}
      </div>
      <div className="z-10 grid grid-cols-3 items-center bg-black/60 px-5 pt-4 pb-[max(16px,env(safe-area-inset-bottom))]">
        <button ref={cancel} type="button" onClick={onClose} className="justify-self-start rounded-[var(--radius-field)] px-3 py-2 text-[16px] font-semibold">{t.cancel}</button>
        <button ref={shutter} type="button" onClick={take} disabled={!ready} aria-label={t.takePhoto}
                className="h-[72px] w-[72px] justify-self-center rounded-full border-4 border-white bg-white/25 transition active:scale-95 disabled:opacity-40" />
        <span />
      </div>
    </div>,
    document.body,
  );
}

/** The list of the 3 photos: a green tick when done, an orange mark when to take again. Each opens its photo. */
function PhotoChecklist({ files, index, onIndex }: {
  files: Partial<Record<PhotoSlot, CheckedFile>>; index: number; onIndex: (n: number) => void;
}) {
  const { t } = useI18n();
  return (
    <nav aria-labelledby="photo-list-title">
      <h2 id="photo-list-title" className="text-[14px] font-semibold text-ink-3">{t.photoList}</h2>
      <ol className="mt-2 grid grid-cols-3 gap-2">
        {PHOTO_SLOTS.map((slot, i) => {
          const item = files[slot];
          const bad = photoRejected(item);
          const done = !!item && !bad;
          const current = i === index;
          const state = bad ? t.photoState.retake : done ? t.photoState.done : t.photoState.todo;
          return (
            <li key={slot}>
              <button type="button" onClick={() => onIndex(i)} aria-current={current ? "step" : undefined}
                      aria-label={`${t.photoOf(i + 1, PHOTO_SLOTS.length, t.photoSlots[slot].title)}, ${state}`}
                      className={`flex h-full w-full items-center gap-1.5 rounded-[var(--radius-field)] border px-2 py-2 text-left transition sm:gap-2 sm:px-3 ${
                        current ? "border-brand bg-brand-soft" : "border-line bg-surface hover:bg-paper-2"}`}>
                <span aria-hidden className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[12.5px] font-semibold tabular ${
                  bad ? "bg-attention text-white" : done ? "bg-ok text-white" : current ? "bg-brand text-white" : "border border-line-2 text-ink-3"}`}>
                  {bad ? "!" : done ? <CheckIcon className="h-3.5 w-3.5" /> : i + 1}
                </span>
                <span aria-hidden className="min-w-0 text-[13.5px] font-medium leading-tight text-ink">
                  <span className="sm:hidden">{t.photoShort[slot]}</span>
                  <span className="hidden sm:inline">{t.photoSlots[slot].title}</span>
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

/**
 * Screen 3, 'Photos of the car', one photo at a time: the checklist, then 'Photo 1 of 3: ...' with an example of
 * the framing. On a phone the camera opens with the outline over the picture; on a computer the photo is uploaded
 * (or dropped on the example). The instant check's warning shows right under the photo, with 'Take it again'.
 */
export function PhotosStep({ files, index, onIndex, onAdd, onRemove, onRetry }: {
  files: Partial<Record<PhotoSlot, CheckedFile>>;
  index: number;
  onIndex: (n: number) => void;
  onAdd: (slot: PhotoSlot, file: File) => void;
  onRemove: (slot: PhotoSlot) => void;
  onRetry: (slot: PhotoSlot) => void;
}) {
  const { t, note } = useI18n();
  const slot = PHOTO_SLOTS[index];
  const item = files[slot];
  const { title, hint } = t.photoSlots[slot];
  const label = t.photoOf(index + 1, PHOTO_SLOTS.length, title);
  const [live] = useState(liveCameraAvailable);
  const [camera, setCamera] = useState(false);
  const [dragging, setDragging] = useState(false);
  const cameraInput = useRef<HTMLInputElement>(null);
  const galleryInput = useRef<HTMLInputElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const shownIndex = useRef(index);

  // A new photo screen: its title takes the focus, so a screen reader says which photo to take.
  useEffect(() => {
    if (shownIndex.current === index) return;
    shownIndex.current = index;
    heading.current?.focus();
  }, [index]);

  const bad = photoRejected(item);
  const issue = item?.quality ? t.notes[item.quality] : item?.check?.quality === "low" ? note(item.check) : null;
  const upload = item ? uploadState(item, !!issue) : null;
  const uploadLabel = !upload ? "" : upload.phase === "sending" ? t.upSending : upload.phase === "checking" ? t.upChecking
    : upload.phase === "done" ? t.upDone : upload.phase === "fix" ? t.upFix : t.upFailed(item?.error ?? "");

  /** Take the photo: the live camera on a phone, else the phone's own camera screen (or the file picker). */
  const shoot = () => (live ? setCamera(true) : cameraInput.current?.click());
  const pick = (file: File | undefined) => file && file.type.startsWith("image/") && onAdd(slot, file);
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    pick(e.dataTransfer.files[0]);
  };

  return (
    <div className="space-y-6">
      <PhotoChecklist files={files} index={index} onIndex={onIndex} />

      <section id={`photo-${slot}`} aria-labelledby="photo-title">
        <h2 id="photo-title" ref={heading} tabIndex={-1} className="text-[20px] font-semibold leading-snug text-ink outline-none">{label}</h2>
        <p className="mt-1 text-[15px] text-ink-3">{hint}</p>

        <input ref={cameraInput} type="file" accept="image/*" capture="environment" className="hidden" tabIndex={-1} aria-hidden
               onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
        <input ref={galleryInput} type="file" accept="image/*" className="hidden" tabIndex={-1} aria-hidden
               onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />

        <div onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={onDrop}
             className={`relative mt-4 flex aspect-[4/3] w-full items-center justify-center overflow-hidden rounded-[var(--radius-card)] border ${
               dragging ? "border-brand bg-brand-soft" : bad ? "border-attention bg-surface" : "border-line bg-surface"}`}>
          {item?.previewUrl ? (
            // eslint-disable-next-line @next/next/no-img-element -- local preview of the customer's own photo
            <img src={item.previewUrl} alt={t.photoAria(title)} className="h-full w-full object-cover" />
          ) : (
            <figure className="flex h-full w-full flex-col items-center justify-center bg-paper-2/60 px-6">
              <FrameOverlay slot={slot} className="w-[72%] max-w-[420px]" />
              <figcaption className="mt-3 text-[14px] text-ink-3">{t.example}</figcaption>
            </figure>
          )}
        </div>

        {item && upload && (
          <div aria-live="polite" className="mt-3 space-y-3">
            <UploadBar state={upload} label={uploadLabel} />
            {upload.phase === "failed" && (
              <button type="button" onClick={() => onRetry(slot)}
                      className="h-10 rounded-[var(--radius-field)] border border-brand px-4 text-[15px] font-semibold text-brand transition hover:bg-brand-soft">
                {t.checkAgain}
              </button>
            )}
            {issue ? (
              <div className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-[var(--radius-field)] border border-attention/40 bg-warn-soft px-4 py-3">
                <p className="flex min-w-0 flex-1 basis-60 items-start gap-2 text-[15px] font-medium text-warn">
                  <span aria-hidden className="mt-0.5 flex h-4.5 w-4.5 shrink-0 items-center justify-center rounded-full bg-attention text-[11px] font-bold text-white">!</span>
                  {issue}
                </p>
                <button id={`retake-${slot}`} type="button" onClick={shoot}
                        className="h-10 rounded-[var(--radius-field)] border border-brand px-4 text-[15px] font-semibold text-brand transition hover:bg-brand-soft">
                  {t.retakePhoto}
                </button>
              </div>
            ) : (
              item.check && (
                <p className="flex items-start gap-2 text-[15px] font-medium text-ok">
                  <CheckIcon className="mt-1 h-3.5 w-3.5 shrink-0" /> {note(item.check)}
                </p>
              )
            )}
          </div>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          {live ? (
            <>
              <button type="button" onClick={shoot}
                      className="inline-flex h-12 flex-1 basis-48 items-center justify-center gap-2 rounded-[var(--radius-field)] border border-brand px-5 text-[16px] font-semibold text-brand transition hover:bg-brand-soft">
                <CameraIcon /> {item ? t.replacePhoto : t.openCamera}
              </button>
              <button type="button" onClick={() => galleryInput.current?.click()}
                      className="h-12 rounded-[var(--radius-field)] px-4 text-[15px] font-semibold text-ink-2 transition hover:bg-paper-2">
                {t.choosePhoto}
              </button>
            </>
          ) : (
            <div className="flex flex-wrap items-center gap-3">
              <button type="button" onClick={() => galleryInput.current?.click()}
                      className="inline-flex h-12 items-center gap-2 rounded-[var(--radius-field)] border border-brand px-5 text-[16px] font-semibold text-brand transition hover:bg-brand-soft">
                <CameraIcon /> {item ? t.replacePhoto : t.uploadPhoto}
              </button>
              {!item && <span className="text-[14px] text-ink-3">{t.dropPhoto}</span>}
            </div>
          )}
          {item && (
            <button type="button" onClick={() => onRemove(slot)} aria-label={`${t.removePhoto}: ${title}`}
                    className="h-12 rounded-[var(--radius-field)] px-4 text-[15px] font-semibold text-ink-2 transition hover:bg-danger-soft hover:text-danger">
              {t.removePhoto}
            </button>
          )}
        </div>
      </section>

      {Object.keys(files).length === 0 && <Notice tone="info">{t.photosOptional}</Notice>}

      {camera && (
        <CameraCapture slot={slot} label={label}
                       onCapture={(file) => { setCamera(false); onAdd(slot, file); }}
                       onClose={() => setCamera(false)}
                       onFail={() => { setCamera(false); cameraInput.current?.click(); }} />
      )}
    </div>
  );
}

function CameraIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M4 8h3l2-3h6l2 3h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z" />
      <circle cx="12" cy="13" r="3.5" />
    </svg>
  );
}
