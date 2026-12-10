"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { checkFile, type FileCheck } from "./api";

export interface CheckedFile {
  file: File;
  previewUrl: string | null;
  check: FileCheck | null; // null while the check runs
  error: string | null;
}

/**
 * Keep the files the customer added, one per slot (for example 'whole_car'). Each file is sent to the backend
 * to be checked as soon as it is added, and its result is stored next to it.
 */
export function useCheckedFiles<Slot extends string>() {
  const [files, setFiles] = useState<Partial<Record<Slot, CheckedFile>>>({});
  const urls = useRef(new Set<string>());

  useEffect(() => {
    const created = urls.current;
    return () => created.forEach((u) => URL.revokeObjectURL(u));
  }, []);

  /**
   * Put a file in a slot and check it with the backend. If the check is already known (`knownCheck`), it is
   * not checked again.
   */
  const add = useCallback(async (slot: Slot, file: File, knownCheck?: FileCheck) => {
    const previewUrl = file.type.startsWith("image/") ? URL.createObjectURL(file) : null;
    if (previewUrl) urls.current.add(previewUrl);
    setFiles((prev) => ({ ...prev, [slot]: { file, previewUrl, check: knownCheck ?? null, error: null } }));
    if (knownCheck) return;
    try {
      const check = await checkFile(file);
      setFiles((prev) => (prev[slot]?.file === file ? { ...prev, [slot]: { ...prev[slot]!, check } } : prev));
    } catch (e) {
      const error = e instanceof Error ? e.message : "Check failed";
      setFiles((prev) => (prev[slot]?.file === file ? { ...prev, [slot]: { ...prev[slot]!, error } } : prev));
    }
  }, []);

  /** Take the file out of a slot. */
  const remove = useCallback((slot: Slot) => {
    setFiles((prev) => {
      const next = { ...prev };
      delete next[slot];
      return next;
    });
  }, []);

  /** Remove every file (used by 'Start again'). */
  const clear = useCallback(() => setFiles({}), []);

  return { files, add, remove, clear };
}
