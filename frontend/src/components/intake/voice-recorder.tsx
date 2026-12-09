"use client";

import { useEffect, useRef, useState } from "react";
import { Mic, Square, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { MAX_RECORDING_SECONDS, baseMedia } from "@/lib/intake";

// Formats the backend accepts, in order of preference: Chrome records WebM,
// Firefox Ogg and Safari MP4.
const CANDIDATES = [
  ["audio/webm", "webm"],
  ["audio/ogg", "ogg"],
  ["audio/mp4", "m4a"],
] as const;

type State =
  | { kind: "idle" }
  | { kind: "recording"; seconds: number }
  | { kind: "done"; url: string; seconds: number }
  | { kind: "error"; message: string };

export function VoiceRecorder({ onChange, disabled }: { onChange: (file: File | null) => void; disabled?: boolean }) {
  const [state, setState] = useState<State>({ kind: "idle" });
  const recorder = useRef<MediaRecorder | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const url = useRef<string | null>(null);

  useEffect(
    () => () => {
      if (timer.current) clearInterval(timer.current);
      recorder.current?.stream.getTracks().forEach((t) => t.stop());
      if (url.current) URL.revokeObjectURL(url.current);
    },
    [],
  );

  async function start() {
    const format = CANDIDATES.find(([type]) => typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(type));
    if (!format || !navigator.mediaDevices?.getUserMedia) {
      setState({ kind: "error", message: "This browser cannot record audio. Attach a recording instead." });
      return;
    }
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setState({ kind: "error", message: "Microphone access was refused." });
      return;
    }
    const [type, ext] = format;
    const rec = new MediaRecorder(stream, { mimeType: type });
    const chunks: Blob[] = [];
    const started = Date.now();
    rec.ondataavailable = (e) => e.data.size > 0 && chunks.push(e.data);
    rec.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      if (timer.current) clearInterval(timer.current);
      const seconds = Math.round((Date.now() - started) / 1000);
      if (seconds < 1 || chunks.length === 0) {
        setState({ kind: "error", message: "The recording is too short." });
        onChange(null);
        return;
      }
      const blob = new Blob(chunks, { type: baseMedia(rec.mimeType) || type });
      if (url.current) URL.revokeObjectURL(url.current);
      url.current = URL.createObjectURL(blob);
      onChange(new File([blob], `voice-declaration.${ext}`, { type: blob.type }));
      setState({ kind: "done", url: url.current, seconds });
    };
    recorder.current = rec;
    rec.start();
    setState({ kind: "recording", seconds: 0 });
    timer.current = setInterval(() => {
      const seconds = Math.floor((Date.now() - started) / 1000);
      if (seconds >= MAX_RECORDING_SECONDS) rec.stop();
      else setState({ kind: "recording", seconds });
    }, 250);
  }

  function discard() {
    if (url.current) URL.revokeObjectURL(url.current);
    url.current = null;
    onChange(null);
    setState({ kind: "idle" });
  }

  const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

  return (
    <div className="space-y-2 rounded-md border p-3">
      <div className="flex flex-wrap items-center gap-3">
        {state.kind === "recording" ? (
          <Button type="button" variant="destructive" onClick={() => recorder.current?.stop()}>
            <Square className="size-4" aria-hidden /> Stop ({mmss(state.seconds)} / {mmss(MAX_RECORDING_SECONDS)})
          </Button>
        ) : (
          <Button type="button" variant="outline" onClick={start} disabled={disabled}>
            <Mic className="size-4" aria-hidden /> {state.kind === "done" ? "Record again" : "Record a voice declaration"}
          </Button>
        )}
        {state.kind === "done" && (
          <>
            <audio controls src={state.url} className="h-9" />
            <span className="text-xs text-muted-foreground">{mmss(state.seconds)}</span>
            <Button type="button" variant="ghost" size="sm" onClick={discard}>
              <Trash2 className="size-4" aria-hidden /> Discard
            </Button>
          </>
        )}
      </div>
      <p className="text-xs text-muted-foreground" role={state.kind === "error" ? "alert" : undefined}>
        {state.kind === "error"
          ? state.message
          : "Optional. Speak in any language; the transcript keeps your words and the original language."}
      </p>
    </div>
  );
}
