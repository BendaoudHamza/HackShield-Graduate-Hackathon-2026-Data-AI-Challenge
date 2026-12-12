"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { checkFile, type FileCheck } from "./api";
import { forget, forgetAll, keep, recallAll } from "./device-store";
import type { QualityIssue } from "./photo-quality";
import type { UploadState } from "./ui";

export interface CheckedFile {
  file: File;
  previewUrl: string | null;
  check: FileCheck | null; // the server's check; null while it runs
  error: string | null; // the server's check could not run
  quality: QualityIssue | null; // the instant check in the browser (photos only); null when fine or not run
  progress: number | null; // the share of the file sent to the server for its check (0 to 1); null once answered
}

/** Where a file stands, for its progress bar. `toFix`: something else found a problem (the photo checks). */
export function uploadState(item: CheckedFile, toFix = false): UploadState {
  if (item.check) return toFix || item.check.quality === "low" ? { phase: "fix" } : { phase: "done" };
  if (item.error) return { phase: "failed" };
  if (item.progress != null && item.progress < 1) return { phase: "sending", fraction: item.progress };
  return { phase: "checking" };
}

/** What is kept on the device for one file. */
interface Kept {
  file: File;
  check: FileCheck | null;
  quality: QualityIssue | null;
}

/**
 * Keep the files the customer added, one per slot (for example 'whole_car'). Each file is sent to the backend
 * to be checked as soon as it is added, and its result is stored next to it. With `quickCheck`, a photo is also
 * checked at once in the browser. With `saveAs`, the files are kept on the device and come back after a reload.
 */
export function useCheckedFiles<Slot extends string>(options: {
  saveAs?: string;
  quickCheck?: (file: File) => Promise<QualityIssue | null | undefined>;
} = {}) {
  const { saveAs, quickCheck } = options;
  const [files, setFiles] = useState<Partial<Record<Slot, CheckedFile>>>({});
  const urls = useRef(new Set<string>());
  const touched = useRef(new Set<string>()); // slots the customer changed since the page opened
  const restored = useRef(false);

  useEffect(() => {
    const created = urls.current;
    return () => created.forEach((u) => URL.revokeObjectURL(u));
  }, []);

  const store = useCallback((slot: Slot, kept: Kept) => {
    if (saveAs) void keep(`${saveAs}:${slot}`, kept);
  }, [saveAs]);

  /** Change one slot's entry, only if it still holds `file` (the customer may have replaced it meanwhile). */
  const patch = useCallback((slot: Slot, file: File, change: Partial<CheckedFile>) => {
    setFiles((prev) => {
      const item = prev[slot];
      if (item?.file !== file) return prev;
      const next = { ...item, ...change };
      store(slot, { file, check: next.check, quality: next.quality });
      return { ...prev, [slot]: next };
    });
  }, [store]);

  /** Send the file to the server's check, with its progress; keep the answer or the error next to it. */
  const runCheck = useCallback(async (slot: Slot, file: File) => {
    patch(slot, file, { error: null, progress: 0 });
    try {
      const check = await checkFile(file, slot, (fraction) => patch(slot, file, { progress: fraction }));
      patch(slot, file, { check, progress: null });
    } catch (e) {
      patch(slot, file, { error: e instanceof Error ? e.message : "Check failed", progress: null });
    }
  }, [patch]);

  /** Show a file in a slot, keep it on the device, and run the checks not known yet. */
  const put = useCallback(async (slot: Slot, file: File, knownCheck?: FileCheck | null, knownQuality?: QualityIssue | null) => {
    const previewUrl = file.type.startsWith("image/") ? URL.createObjectURL(file) : null;
    if (previewUrl) urls.current.add(previewUrl);
    const quality = knownQuality ?? null;
    const progress = knownCheck ? null : 0;
    setFiles((prev) => ({ ...prev, [slot]: { file, previewUrl, check: knownCheck ?? null, error: null, quality, progress } }));
    store(slot, { file, check: knownCheck ?? null, quality });
    if (quickCheck && knownQuality === undefined && previewUrl) {
      // Never wait for, nor block on, the instant check: if it cannot run, there is just no warning.
      void quickCheck(file).then((issue) => issue && patch(slot, file, { quality: issue }));
    }
    if (knownCheck) return;
    await runCheck(slot, file);
  }, [patch, quickCheck, runCheck, store]);

  /** Check a file again whose check could not run (the connection dropped...). */
  const retry = useCallback((slot: Slot) => {
    const item = files[slot];
    if (item && !item.check) void runCheck(slot, item.file);
  }, [files, runCheck]);

  /**
   * Put a file in a slot and check it. A check already known (`knownCheck`, `knownQuality`) is not run again.
   */
  const add = useCallback(async (slot: Slot, file: File, knownCheck?: FileCheck | null, knownQuality?: QualityIssue | null) => {
    touched.current.add(slot);
    await put(slot, file, knownCheck, knownQuality);
  }, [put]);

  // Bring back the files kept on the device, once. A slot the customer filled meanwhile keeps the new file.
  useEffect(() => {
    if (!saveAs || restored.current) return;
    restored.current = true;
    void recallAll<Kept>(`${saveAs}:`).then((kept) => {
      for (const [slot, k] of Object.entries(kept)) {
        if (touched.current.has(slot) || !(k?.file instanceof Blob)) continue;
        // A check that never finished (the page was closed) runs again; a finished one is kept.
        void put(slot as Slot, k.file, k.check, k.check ? (k.quality ?? null) : undefined);
      }
    });
  }, [saveAs, put]);

  /** Take the file out of a slot. */
  const remove = useCallback((slot: Slot) => {
    touched.current.add(slot);
    if (saveAs) void forget(`${saveAs}:${slot}`);
    setFiles((prev) => {
      const next = { ...prev };
      delete next[slot];
      return next;
    });
  }, [saveAs]);

  /** Remove every file (used by 'Start again' and once the claim is sent). */
  const clear = useCallback(() => {
    if (saveAs) void forgetAll(`${saveAs}:`);
    setFiles({});
  }, [saveAs]);

  return { files, add, remove, clear, retry };
}
