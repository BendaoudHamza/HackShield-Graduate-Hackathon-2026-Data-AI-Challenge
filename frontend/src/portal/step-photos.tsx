"use client";

import { useRef } from "react";

import type { CheckedFile } from "./files";
import { CarSilhouette } from "./ui";

export type PhotoSlot = "damage_closeup" | "whole_car" | "number_plate";

/**
 * The 3 guided photos: the slot name sent to the backend, the title, and the help shown before a photo is
 * added.
 */
export const PHOTO_SLOTS: { slot: PhotoSlot; title: string; hint: string }[] = [
  { slot: "damage_closeup", title: "Damage close-up", hint: "Fill the frame with the damaged part" },
  { slot: "whole_car", title: "Whole car", hint: "Step back so the whole side is visible" },
  { slot: "number_plate", title: "Number plate", hint: "Make sure every character is readable" },
];

/**
 * One photo card: shows the photo and the check result. If the photo is not good (too dark, too small...),
 * the card turns orange with a 'Retake photo' button.
 */
function PhotoCard({
  title, hint, item, onPick,
}: {
  title: string;
  hint: string;
  item: CheckedFile | undefined;
  onPick: (file: File) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const bad = item?.check?.quality === "low" || !!item?.error;
  const checking = item && !item.check && !item.error;

  return (
    <div className={`flex flex-col rounded-xl border bg-white p-5 ${bad ? "border-2 border-orange-700" : "border-slate-200"}`}>
      <input ref={input} type="file" accept="image/*" className="hidden"
             onChange={(e) => { const f = e.target.files?.[0]; if (f) onPick(f); e.target.value = ""; }} />
      <button type="button" onClick={() => input.current?.click()}
              className={`relative flex aspect-[7/4] w-full items-center justify-center overflow-hidden rounded-lg ${
                item?.previewUrl ? "bg-slate-800" : "bg-slate-200/70 hover:bg-slate-200"}`}>
        {item?.previewUrl ? (
          // eslint-disable-next-line @next/next/no-img-element -- local preview of the customer's own file
          <img src={item.previewUrl} alt={title} className={`h-full w-full object-cover ${bad ? "opacity-40" : ""}`} />
        ) : (
          <CarSilhouette className="w-3/5" />
        )}
        {bad && item?.check?.note.startsWith("Too dark") && (
          <span className="absolute text-[15px] text-slate-200">Too dark to read</span>
        )}
        {!item && <span className="absolute bottom-3 rounded-md bg-white/90 px-3 py-1 text-sm font-medium text-blue-700">Add photo</span>}
      </button>
      <div className="mt-4 text-lg font-semibold text-slate-900">{title}</div>
      <div className={`mt-1 text-[15px] ${bad ? "text-orange-700" : item?.check ? "text-emerald-800" : "text-slate-500"}`}>
        {!item && hint}
        {checking && "Checking…"}
        {item?.error && `Could not check: ${item.error}`}
        {item?.check && (bad ? item.check.note.replace(/^Too dark to read\. /, "") : item.check.note)}
      </div>
      {bad && (
        <button type="button" onClick={() => input.current?.click()}
                className="mt-4 h-[52px] rounded-lg border border-orange-700 text-[15px] font-semibold text-orange-800 hover:bg-orange-50">
          Retake photo
        </button>
      )}
    </div>
  );
}

/** Screen 3, 'Photos of the car': the 3 photo cards side by side. */
export function PhotosStep({
  files, onAdd,
}: {
  files: Partial<Record<PhotoSlot, CheckedFile>>;
  onAdd: (slot: PhotoSlot, file: File) => void;
}) {
  return (
    <div className="grid max-w-[1220px] gap-6 md:grid-cols-3">
      {PHOTO_SLOTS.map(({ slot, title, hint }) => (
        <PhotoCard key={slot} title={title} hint={hint} item={files[slot]} onPick={(f) => onAdd(slot, f)} />
      ))}
    </div>
  );
}
