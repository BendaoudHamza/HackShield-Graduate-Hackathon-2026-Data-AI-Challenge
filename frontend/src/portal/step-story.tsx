"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import { Field } from "./ui";

export interface VoiceNote {
  blob: Blob;
  seconds: number;
  levels: number[];
  extension: string;
}

/** Show a duration as minutes:seconds, for example 42 -> '0:42'. */
function formatSeconds(total: number) {
  return `${Math.floor(total / 60)}:${String(Math.floor(total % 60)).padStart(2, "0")}`;
}

/** Draw the sound bars of the recording. `live` makes the bars move while recording. */
function Waveform({ levels, live }: { levels: number[]; live?: boolean }) {
  const bars = levels.length > 24 ? levels.filter((_, i) => i % Math.ceil(levels.length / 24) === 0) : levels;
  return (
    <div className="flex h-8 flex-1 items-center gap-[5px]">
      <span className="h-[3px] w-10 rounded bg-blue-600" />
      {bars.map((level, i) => (
        <span key={i} className={`w-[3px] rounded bg-blue-600 ${live ? "transition-all" : ""}`}
              style={{ height: `${Math.max(6, Math.min(30, 6 + level * 60))}px` }} />
      ))}
      <span className="h-[3px] flex-1 rounded bg-blue-600" />
    </div>
  );
}

/** The voice card: a microphone button to record, stop, listen again or clear the voice statement. */
function VoiceRecorder({ voice, onChange }: { voice: VoiceNote | null; onChange: (v: VoiceNote | null) => void }) {
  const [recording, setRecording] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [liveLevels, setLiveLevels] = useState<number[]>([]);
  const [error, setError] = useState<string | null>(null);
  const stopRef = useRef<(() => void) | null>(null);

  // Stop the recording if the customer leaves this screen while recording.
  useEffect(() => () => stopRef.current?.(), []);

  /**
   * Start recording: ask for the microphone, record the sound, and measure its loudness every 150 ms to draw
   * the bars. When it stops, the recording is given to the parent with its length.
   */
  async function start() {
    setError(null);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setError("We could not use your microphone. Check the browser permission, or write your description.");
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
      setLiveLevels(levels.slice(-24));
      setElapsed((Date.now() - began) / 1000);
    }, 150);

    recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    recorder.onstop = () => {
      clearInterval(tick);
      stream.getTracks().forEach((t) => t.stop());
      void audio.close();
      const type = recorder.mimeType || "audio/webm";
      onChange({
        blob: new Blob(chunks, { type }),
        seconds: (Date.now() - began) / 1000,
        levels,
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

  /**
   * A link to the recording so the audio player can play it. The link is freed when the recording changes.
   */
  const audioUrl = useMemo(() => (voice ? URL.createObjectURL(voice.blob) : null), [voice]);
  useEffect(() => () => {
    if (audioUrl) URL.revokeObjectURL(audioUrl);
  }, [audioUrl]);

  const levels = recording ? liveLevels : voice?.levels ?? [];
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-6 rounded-xl border border-slate-200 bg-white px-6 py-6">
        <button
          type="button"
          onClick={() => (recording ? stopRef.current?.() : start())}
          aria-label={recording ? "Stop recording" : "Record a voice statement"}
          className={`flex h-[70px] w-[70px] shrink-0 items-center justify-center rounded-full text-white transition ${
            recording ? "animate-pulse bg-rose-600" : "bg-blue-600 hover:brightness-110"
          }`}
        >
          {recording ? (
            <span className="h-5 w-5 rounded-sm bg-white" />
          ) : (
            <svg viewBox="0 0 24 24" className="h-7 w-7" fill="none" stroke="currentColor" strokeWidth={2} aria-hidden>
              <rect x="9" y="3" width="6" height="11" rx="3" />
              <path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" strokeLinecap="round" />
            </svg>
          )}
        </button>
        <div className="min-w-0 flex-1">
          <div className="text-lg font-semibold text-slate-900">
            {recording ? `Recording · ${formatSeconds(elapsed)}` : voice ? `Voice statement · ${formatSeconds(voice.seconds)}` : "Voice statement"}
          </div>
          {recording || voice ? (
            <div className="mt-2 flex items-center gap-6">
              <Waveform levels={levels} live={recording} />
              {voice && !recording && (
                <button type="button" onClick={() => onChange(null)} className="text-[15px] font-medium text-emerald-800 hover:underline">
                  Clear audio
                </button>
              )}
            </div>
          ) : (
            <div className="mt-1 text-[15px] text-slate-500">Tap the microphone and speak. Tap again to stop.</div>
          )}
        </div>
      </div>
      {audioUrl && !recording && <audio controls src={audioUrl} className="h-10 w-full max-w-md" />}
      {error && <p className="text-sm text-rose-700">{error}</p>}
      <p className="text-[15px] text-slate-500">
        We turn your recording into text so an advisor can read it. Nothing is shared outside VeriClaim.
      </p>
    </div>
  );
}

/** Screen 2, 'What happened?': the written description and the voice recorder. */
export function StoryStep({
  description, onDescription, voice, onVoice,
}: {
  description: string;
  onDescription: (v: string) => void;
  voice: VoiceNote | null;
  onVoice: (v: VoiceNote | null) => void;
}) {
  return (
    <div className="max-w-[960px] space-y-6">
      <Field label="Your description">
        <textarea
          value={description}
          onChange={(e) => onDescription(e.target.value)}
          rows={5}
          maxLength={5000}
          placeholder="Where were you, what happened, which part of the car is damaged?"
          className="w-full resize-y rounded-lg border border-slate-300 bg-white px-4 py-3 text-base text-slate-900 outline-none focus:border-slate-900 focus:ring-1 focus:ring-slate-900"
        />
      </Field>
      <VoiceRecorder voice={voice} onChange={onVoice} />
    </div>
  );
}
