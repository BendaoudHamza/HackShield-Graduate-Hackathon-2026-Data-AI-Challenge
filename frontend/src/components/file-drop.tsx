"use client";

import clsx from "clsx";
import { Upload } from "lucide-react";
import { useId, useState } from "react";

export function FileDrop({
  accept,
  multiple = false,
  hint,
  onFiles,
  disabled,
}: {
  accept: string;
  multiple?: boolean;
  hint: string;
  onFiles: (files: File[]) => void;
  disabled?: boolean;
}) {
  const id = useId();
  const [over, setOver] = useState(false);
  return (
    <label
      htmlFor={id}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        if (!disabled) onFiles(Array.from(e.dataTransfer.files).slice(0, multiple ? 20 : 1));
      }}
      className={clsx(
        "flex cursor-pointer flex-col items-center gap-2 rounded-[var(--radius-panel)] border-2 border-dashed px-6 py-8 text-center transition-colors",
        over ? "border-evidence bg-evidence-tint" : "border-line-strong bg-panel hover:border-ink-faint",
        disabled && "pointer-events-none opacity-60",
      )}
    >
      <Upload className="size-5 text-ink-soft" aria-hidden />
      <span className="text-sm font-medium text-ink">Glissez un fichier ici ou cliquez pour le choisir</span>
      <span className="text-xs text-ink-faint">{hint}</span>
      <input
        id={id}
        type="file"
        accept={accept}
        multiple={multiple}
        disabled={disabled}
        className="sr-only"
        onChange={(e) => {
          if (e.target.files) onFiles(Array.from(e.target.files));
          e.target.value = "";
        }}
      />
    </label>
  );
}
