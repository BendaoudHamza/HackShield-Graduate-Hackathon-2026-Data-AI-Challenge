"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import { useI18n } from "./i18n";
import { Field, inputTone } from "./ui";
import { toWav } from "./wav";

/** The longest statement: the recording stops by itself here (the server transcribes up to 3 minutes). */
export const MAX_RECORD_SECONDS = 180;

export interface VoiceNote {
  blob: Blob;
  seconds: number;
  levels: number[];
  extension: string;
}

/** A duration as minutes:seconds, for example 42 -> '0:42'. */
function formatSeconds(total: number) {
  return `${Math.floor(total / 60)}:${String(Math.floor(total % 60)).padStart(2, "0")}`;
}

/** The sound bars of the recording. `live` makes them move while recording. */
function Waveform({ levels, live }: { levels: number[]; live?: boolean }) {
  const bars = levels.length > 32 ? levels.filter((_, i) => i % Math.ceil(levels.length / 32) === 0) : levels;
  return (
    <div className="flex h-8 flex-1 items-center gap-[3px]" aria-hidden>
      {bars.map((level, i) => (
        <span key={i} className={`w-[3px] rounded-full ${live ? "bg-danger transition-all" : "bg-brand"}`}
              style={{ height: `${Math.max(4, Math.min(30, 4 + level * 64))}px` }} />
      ))}
      <span className="h-px flex-1 bg-line-2" />
    </div>
  );
}

/** The voice card: a microphone button to record, stop, listen again or delete the voice statement. */
function VoiceRecorder({ voice, onChange }: { voice: VoiceNote | null; onChange: (v: VoiceNote | null) => void }) {
  const { t } = useI18n();
  const [recording, setRecording] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [liveLevels, setLiveLevels] = useState<number[]>([]);
  const [error, setError] = useState<string | null>(null);
  const stopRef = useRef<(() => void) | null>(null);

  // Stop the recording if the customer leaves this screen while recording.
  useEffect(() => () => stopRef.current?.(), []);

  /**
   * Start recording: ask for the microphone, record, and measure the loudness every 150 ms to draw the bars.
   * When it stops, the recording is given to the parent with its length.
   */
  async function start() {
    setError(null);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setError(t.micError);
      return;
    }
    const recorder = new MediaRecorder(stream);
    const chunks: Blob[] = [];
    const levels: number[] = [];
    const audio = new AudioContext();
    const analyser = audio.createAnalyser();
    analyser.fftSize = 256;
    audio.createMediaStreamSource(stream).connect(analyser);
    const buffer = new Uint8Array(analyser.frequencyBinCount);
    const began = Date.now();
    const tick = setInterval(() => {
      analyser.getByteTimeDomainData(buffer);
      let peak = 0;
      for (const v of buffer) peak = Math.max(peak, Math.abs(v - 128) / 128);
      levels.push(peak);
      setLiveLevels(levels.slice(-32));
      const seconds = (Date.now() - began) / 1000;
      setElapsed(seconds);
      if (seconds >= MAX_RECORD_SECONDS && recorder.state !== "inactive") recorder.stop();
    }, 150);

    recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    recorder.onstop = async () => {
      clearInterval(tick);
      stream.getTracks().forEach((track) => track.stop());
      void audio.close();
      const seconds = Math.min(MAX_RECORD_SECONDS, (Date.now() - began) / 1000);
      const type = recorder.mimeType || "audio/webm";
      const recorded = new Blob(chunks, { type });
      // Sent as 16 kHz WAV, the format the speech model reads; as recorded if this browser cannot convert it.
      const wav = await toWav(recorded);
      onChange(wav ? { blob: wav, seconds, levels, extension: "wav" } : {
        blob: recorded, seconds, levels,
        extension: type.includes("ogg") ? "ogg" : type.includes("mp4") ? "m4a" : "webm",
      });
      setRecording(false);
    };
    stopRef.current = () => recorder.state !== "inactive" && recorder.stop();
    recorder.start();
    setLiveLevels([]);
    setElapsed(0);
    setRecording(true);
  }

  /** A link to the recording for the audio player, freed when the recording changes. */
  const audioUrl = useMemo(() => (voice ? URL.createObjectURL(voice.blob) : null), [voice]);
  useEffect(() => () => {
    if (audioUrl) URL.revokeObjectURL(audioUrl);
  }, [audioUrl]);

  const levels = recording ? liveLevels : voice?.levels ?? [];
  return (
    <div className="space-y-3">
      <div className={`rounded-[var(--radius-card)] border bg-surface p-5 ${recording ? "border-danger/40" : "border-line"}`}>
        <div className="flex items-center gap-5">
          <button
            type="button"
            onClick={() => (recording ? stopRef.current?.() : start())}
            aria-label={recording ? t.stopAria : t.recordAria}
            aria-pressed={recording}
            className={`relative flex h-14 w-14 shrink-0 items-center justify-center rounded-full text-white transition ${
              recording ? "bg-danger" : "bg-brand hover:bg-brand-hover"}`}
          >
            {recording && <span className="absolute inset-0 animate-ping rounded-full bg-danger/30" />}
            {recording ? (
              <span className="relative h-4 w-4 rounded-[3px] bg-white" />
            ) : (
              <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" stroke="currentColor" strokeWidth={2} aria-hidden>
                <rect x="9" y="3" width="6" height="11" rx="3" />
                <path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" strokeLinecap="round" />
              </svg>
            )}
          </button>
          <div className="min-w-0 flex-1">
            <div className="text-[16px] font-semibold text-ink tabular" aria-live="polite">
              {recording ? t.recording(formatSeconds(elapsed)) : voice ? t.voiceDone(formatSeconds(voice.seconds)) : t.voiceTitle}
            </div>
            {recording || voice ? (
              <div className="mt-2"><Waveform levels={levels} live={recording} /></div>
            ) : (
              <div className="mt-0.5 text-[14px] text-ink-3">{t.voiceIdle}</div>
            )}
          </div>
        </div>
        {audioUrl && !recording && (
          <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-line pt-4">
            <audio controls src={audioUrl} className="h-9 max-w-full flex-1" />
            <button type="button" onClick={() => onChange(null)}
                    className="text-[14px] font-semibold text-danger underline-offset-4 hover:underline">
              {t.clearAudio}
            </button>
          </div>
        )}
      </div>
      {error && <p role="alert" className="text-[14px] text-danger">{error}</p>}
      <p className="text-[14px] leading-snug text-ink-3">{t.voicePrivacy}</p>
    </div>
  );
}

/** At least this many characters, unless there is a voice statement (same rule as the backend triage). */
export const MIN_STORY = 30;

/** Screen 2, 'What happened?': the written description (30 characters at least), or a voice statement. */
export function StoryStep({
  description, onDescription, voice, onVoice, error,
}: {
  description: string;
  onDescription: (v: string) => void;
  voice: VoiceNote | null;
  onVoice: (v: VoiceNote | null) => void;
  error?: string;
}) {
  const { t } = useI18n();
  const length = description.trim().length;
  const missing = voice ? 0 : Math.max(0, MIN_STORY - length);
  return (
    <div className="space-y-6">
      <Field id="field-description" label={t.description} required={!voice} error={error}
             hint={<span className="flex justify-between gap-3"><span>{t.storyHint}</span>
               <span className="shrink-0 tabular">{missing && length ? t.charsMissing(missing) : t.charCount(description.length)}</span></span>}>
        {(input) => (
          <textarea
            {...input}
            value={description}
            onChange={(e) => onDescription(e.target.value)}
            rows={6}
            maxLength={5000}
            placeholder={t.descriptionPlaceholder}
            className={`w-full resize-y rounded-[var(--radius-field)] border bg-surface px-4 py-3 text-[16px] leading-relaxed text-ink outline-none transition placeholder:text-ink-3 focus:ring-2 ${inputTone(error)}`}
          />
        )}
      </Field>
      <div className="flex items-center gap-4 text-[13px] font-semibold uppercase tracking-[0.12em] text-ink-3" aria-hidden>
        <span className="h-px flex-1 bg-line" />{t.or}<span className="h-px flex-1 bg-line" />
      </div>
      <VoiceRecorder voice={voice} onChange={onVoice} />
    </div>
  );
}
