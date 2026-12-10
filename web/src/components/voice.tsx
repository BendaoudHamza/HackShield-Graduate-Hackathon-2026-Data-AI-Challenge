// Voice in the client space: dictation for the chat box and an optional voice statement attached
// to the claim. Both only appear when the server has speech-to-text (GET /api/capabilities).
// Recording happens in the browser (MediaRecorder); transcription happens on the local server.
import { Button, InlineLoading, InlineNotification } from '@carbon/react';
import { Microphone, MicrophoneFilled, StopFilledAlt, TrashCan } from '@carbon/icons-react';
import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { CHAT_TEXTS, type Lang } from '../i18n';
import type { Capabilities } from '../types';

export const MAX_RECORD_S = 60;

// Container formats the server accepts, in the browser's order of preference.
const MIME_TYPES: [string, string][] = [
  ['audio/webm;codecs=opus', '.webm'],
  ['audio/webm', '.webm'],
  ['audio/ogg;codecs=opus', '.ogg'],
  ['audio/mp4', '.m4a'],
];

let capabilities: Promise<Capabilities> | null = null;

/** What this server can do; voice=false hides every microphone control. Fetched once per page. */
export function useCapabilities(): Capabilities {
  const [caps, setCaps] = useState<Capabilities>({ voice: false, llm: false });
  useEffect(() => {
    capabilities ??= api.get<Capabilities>('/api/capabilities').catch(() => ({ voice: false, llm: false }));
    let alive = true;
    void capabilities.then((c) => alive && setCaps(c));
    return () => {
      alive = false;
    };
  }, []);
  return caps;
}

type RecorderError = 'denied' | 'unsupported' | null;

/** Click to start, click to stop, stops by itself after 60 s; `onDone` gets the recording. */
export function useRecorder(onDone: (file: File, seconds: number) => void) {
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<RecorderError>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const timer = useRef<number | null>(null);
  const started = useRef(0);
  const done = useRef(onDone);
  done.current = onDone;

  const cleanup = () => {
    if (timer.current !== null) window.clearInterval(timer.current);
    timer.current = null;
  };
  useEffect(
    () => () => {
      cleanup();
      if (recorder.current?.state === 'recording') recorder.current.stop();
    },
    [],
  );

  const stop = () => {
    if (recorder.current?.state === 'recording') recorder.current.stop();
  };

  const start = async () => {
    setError(null);
    const choice = MIME_TYPES.find(([m]) => typeof MediaRecorder !== 'undefined' && MediaRecorder.isTypeSupported(m));
    if (!navigator.mediaDevices?.getUserMedia || !choice) {
      setError('unsupported');
      return;
    }
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setError('denied');
      return;
    }
    const [mimeType, ext] = choice;
    const rec = new MediaRecorder(stream, { mimeType });
    const chunks: Blob[] = [];
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    rec.onstop = () => {
      cleanup();
      stream.getTracks().forEach((track) => track.stop());
      setRecording(false);
      const secs = Math.min(MAX_RECORD_S, Math.round((Date.now() - started.current) / 1000));
      const blob = new Blob(chunks, { type: mimeType.split(';')[0] });
      if (blob.size) done.current(new File([blob], `recording${ext}`, { type: blob.type }), secs);
    };
    recorder.current = rec;
    started.current = Date.now();
    setSeconds(0);
    setRecording(true);
    rec.start(1000);
    timer.current = window.setInterval(() => {
      const s = Math.floor((Date.now() - started.current) / 1000);
      setSeconds(s);
      if (s >= MAX_RECORD_S) stop();
    }, 250);
  };

  return { recording, seconds, error, start, stop };
}

function RecorderError({ lang, error }: { lang: Lang; error: RecorderError }) {
  const c = CHAT_TEXTS[lang];
  if (!error) return null;
  return (
    <InlineNotification
      kind="info"
      lowContrast
      hideCloseButton
      title={error === 'denied' ? c.micDenied : c.micUnsupported}
      role="status"
    />
  );
}

/** Microphone button of the chat box: the transcript is returned to `onText`, never sent by itself. */
export function MicButton({
  lang,
  sessionId,
  disabled,
  onText,
  onBusy,
  compact = false,
}: {
  lang: Lang;
  /** Small ghost icon next to the message box (assistant panel). */
  compact?: boolean;
  sessionId: string | null;
  disabled: boolean;
  onText: (text: string) => void;
  onBusy: (busy: boolean) => void;
}) {
  const c = CHAT_TEXTS[lang];
  const [transcribing, setTranscribing] = useState(false);
  const [failed, setFailed] = useState(false);
  const rec = useRecorder(async (file) => {
    if (!sessionId) return;
    setTranscribing(true);
    onBusy(true);
    setFailed(false);
    const body = new FormData();
    body.append('session_id', sessionId);
    body.append('lang', lang);
    body.append('file', file, file.name);
    try {
      const out = await api.postForm<{ text: string }>('/api/chat/voice', body);
      if (out.text.trim()) onText(out.text.trim());
      else setFailed(true);
    } catch {
      setFailed(true);
    } finally {
      setTranscribing(false);
      onBusy(false);
    }
  });

  return (
    <>
      <Button
        kind={rec.recording ? 'danger--tertiary' : compact ? 'ghost' : 'tertiary'}
        size="md"
        hasIconOnly
        renderIcon={rec.recording ? StopFilledAlt : Microphone}
        iconDescription={rec.recording ? c.micStop : c.micStart}
        tooltipPosition="top"
        aria-pressed={rec.recording}
        onClick={() => (rec.recording ? rec.stop() : void rec.start())}
        disabled={(disabled && !rec.recording) || transcribing || !sessionId}
        className="vc-mic"
      />
      <div className="vc-mic__status" aria-live="polite">
        {rec.recording && (
          <p className="vc-mic__recording">
            <MicrophoneFilled aria-hidden="true" /> {c.micRecording(rec.seconds)}
          </p>
        )}
        {transcribing && <InlineLoading description={c.transcribing} />}
        {failed && <InlineNotification kind="info" lowContrast hideCloseButton title={c.voiceError} role="status" />}
        <RecorderError lang={lang} error={rec.error} />
      </div>
    </>
  );
}

/** Optional voice statement attached to the claim (wizard documents step and chat). */
export function VoiceStatementRecorder({
  lang,
  audio,
  onChange,
}: {
  lang: Lang;
  audio: { file: File; seconds: number } | null;
  onChange: (audio: { file: File; seconds: number } | null) => void;
}) {
  const c = CHAT_TEXTS[lang];
  const rec = useRecorder((file, seconds) => onChange({ file: new File([file], `voice-statement${file.name.slice(file.name.lastIndexOf('.'))}`, { type: file.type }), seconds }));
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!audio) {
      setUrl(null);
      return;
    }
    const u = URL.createObjectURL(audio.file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [audio]);

  return (
    <section className="vc-voice" aria-labelledby="voice-title">
      <h3 className="vc-voice__title" id="voice-title">
        {c.voiceTitle}
      </h3>
      <p className="vc-helper">{c.voiceHelp}</p>
      <div className="vc-row" style={{ marginTop: '0.75rem' }}>
        <Button
          kind={rec.recording ? 'danger--tertiary' : 'tertiary'}
          size="md"
          renderIcon={rec.recording ? StopFilledAlt : Microphone}
          aria-pressed={rec.recording}
          onClick={() => (rec.recording ? rec.stop() : void rec.start())}
        >
          {rec.recording ? c.micStop : audio ? c.voiceAgain : c.voiceRecord}
        </Button>
        {audio && !rec.recording && (
          <Button kind="ghost" size="md" renderIcon={TrashCan} onClick={() => onChange(null)}>
            {c.voiceRemove}
          </Button>
        )}
      </div>
      <div aria-live="polite">
        {rec.recording && (
          <p className="vc-mic__recording">
            <MicrophoneFilled aria-hidden="true" /> {c.micRecording(rec.seconds)}
          </p>
        )}
        {audio && !rec.recording && url && (
          <div className="vc-voice__ready">
            <p className="vc-helper">{c.voiceReady(audio.seconds)}</p>
            <audio controls src={url} aria-label={c.voicePlayer} preload="metadata" />
          </div>
        )}
      </div>
      <RecorderError lang={lang} error={rec.error} />
    </section>
  );
}
