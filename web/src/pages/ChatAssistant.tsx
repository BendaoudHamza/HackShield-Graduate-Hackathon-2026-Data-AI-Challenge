// Chat assistant of the client space: the conversation (messages, quick replies, files, microphone).
// It only renders the state the API returns; ClientHome owns the shared draft and the floating panel
// around it is components/ChatBubble.tsx.
import { Button, IconButton, InlineLoading, InlineNotification, TextInput } from '@carbon/react';
import { Document, Image as ImageIcon, Send, Upload } from '@carbon/icons-react';
import { useEffect, useRef, useState } from 'react';
import { AiLabel } from '../components/common';
import { MicButton } from '../components/voice';
import { CHAT_TEXTS, CLIENT_TEXTS, type Lang } from '../i18n';
import type { ChatState } from '../types';
import { MAX_PHOTOS, PHOTO_EXT, QUOTE_EXT } from './claimDraft';

export interface ChatPanelProps {
  lang: Lang;
  chat: ChatState | null;
  busy: boolean;
  error: string | null;
  demoPhotoMissing: boolean;
  voice: boolean;
  onSend: (text: string, dictated: boolean) => void;
  onFiles: (kind: 'photo' | 'quote', files: File[]) => void;
  onDemoPhoto: () => void;
  onDemoQuote: () => void;
}

export function ChatPanel({
  lang,
  chat,
  busy,
  error,
  demoPhotoMissing,
  voice,
  onSend,
  onFiles,
  onDemoPhoto,
  onDemoQuote,
}: ChatPanelProps) {
  const c = CHAT_TEXTS[lang];
  const t = CLIENT_TEXTS[lang];
  const [text, setText] = useState('');
  const [dictated, setDictated] = useState(false); // the box holds text from the microphone
  const [listening, setListening] = useState(false);
  const logRef = useRef<HTMLOListElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const photoInput = useRef<HTMLInputElement>(null);
  const quoteInput = useRef<HTMLInputElement>(null);
  const count = chat?.transcript.length ?? 0;

  // Keep the newest message in view (inside the log only: the page itself does not jump).
  useEffect(() => {
    const log = logRef.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [count, busy]);

  const send = (value: string) => {
    const v = value.trim();
    if (!v || busy) return;
    onSend(v, dictated && v === text.trim());
    setText('');
    setDictated(false);
    inputRef.current?.focus();
  };

  const slot = chat?.slot;
  const photos = chat?.draft.photos.length ?? 0;
  // The intro shows until the first answer; then it is the "i" toggletip in the panel header.
  const answered = !!chat?.transcript.some((m) => m.role === 'client');
  const hasActions = !!chat && (chat.quick_replies.length > 0 || slot === 'photos' || slot === 'quote');

  return (
    <div className="vc-chat">
      {!answered && <p className="vc-helper vc-chat__help">{c.chatHelp}</p>}

      <ol className="vc-chat__log" ref={logRef} role="log" aria-live="polite" aria-label={c.log} tabIndex={0}>
        {(chat?.transcript ?? []).map((m, i) =>
          m.kind === 'message' ? (
            <li key={i} className={`vc-bubble vc-bubble--${m.role}`}>
              <span className="vc-sr-only">{m.role === 'client' ? c.you : c.assistantName} : </span>
              <p className="vc-bubble__text">{m.text}</p>
              {m.dictated && <span className="vc-bubble__dictated">{c.dictated}</span>}
              {m.ai_used && (
                <p className="vc-bubble__ai">
                  <AiLabel text={c.aiReply} lang={lang} />
                  <span>{c.aiReply}</span>
                </p>
              )}
            </li>
          ) : (
            <li key={i} className="vc-chat__event">
              {m.text}
            </li>
          ),
        )}
        {busy && (
          <li className="vc-chat__event">
            <InlineLoading description={c.thinking} />
          </li>
        )}
      </ol>

      {hasActions && (
        <div className="vc-chat__quick" role="group" aria-label={c.quickReplies}>
          {chat.quick_replies.map((q) => (
            <Button key={q} kind="tertiary" size="sm" onClick={() => send(q)} disabled={busy}>
              {q}
            </Button>
          ))}
          {slot === 'photos' && (
            <>
          <Button kind="tertiary" size="sm" renderIcon={Upload} onClick={() => photoInput.current?.click()} disabled={busy || photos >= MAX_PHOTOS}>
            {c.addPhoto}
          </Button>
          <Button kind="ghost" size="sm" renderIcon={ImageIcon} onClick={onDemoPhoto} disabled={busy || photos >= MAX_PHOTOS}>
            {t.addDemoPhoto}
          </Button>
          <input
            ref={photoInput}
            type="file"
            accept={PHOTO_EXT.join(',')}
            multiple
            hidden
            onChange={(e) => {
              onFiles('photo', Array.from(e.target.files ?? []));
              e.target.value = '';
            }}
          />
            </>
          )}
          {slot === 'quote' && (
            <>
          <Button kind="tertiary" size="sm" renderIcon={Upload} onClick={() => quoteInput.current?.click()} disabled={busy}>
            {c.addQuote}
          </Button>
          <Button kind="ghost" size="sm" renderIcon={Document} onClick={onDemoQuote} disabled={busy}>
            {t.demoQuote}
          </Button>
          <input
            ref={quoteInput}
            type="file"
            accept={QUOTE_EXT.join(',')}
            hidden
            onChange={(e) => {
              onFiles('quote', Array.from(e.target.files ?? []).slice(0, 1));
              e.target.value = '';
            }}
          />
            </>
          )}
        </div>
      )}
      {demoPhotoMissing && slot === 'photos' && (
        <InlineNotification kind="info" lowContrast hideCloseButton title={t.demoPhotoMissing} subtitle={t.demoPhotoMissingText} />
      )}
      {error && <InlineNotification kind="error" lowContrast hideCloseButton title={c.chatError} subtitle={error} role="alert" />}

      <form
        className="vc-chat__input"
        onSubmit={(e) => {
          e.preventDefault();
          send(text);
        }}
      >
        <TextInput
          id="chat-input"
          ref={inputRef}
          labelText={c.inputLabel}
          hideLabel
          placeholder={c.inputPlaceholder}
          maxLength={1000}
          value={text}
          onChange={(e) => {
            setText(e.target.value.slice(0, 1000));
            if (!e.target.value.trim()) setDictated(false);
          }}
          autoComplete="off"
          disabled={listening}
        />
        {voice && (
          <MicButton
            lang={lang}
            compact
            sessionId={chat?.session_id ?? null}
            disabled={busy}
            onBusy={setListening}
            onText={(said) => {
              setText((prev) => `${prev.trim() ? `${prev.trim()} ` : ''}${said}`.slice(0, 1000));
              setDictated(true);
              inputRef.current?.focus();
            }}
          />
        )}
        <IconButton
          type="submit"
          kind="primary"
          size="md"
          label={c.reply}
          align="top-end"
          className="vc-chat__send"
          disabled={busy || listening || !text.trim() || !chat}
        >
          <Send />
        </IconButton>
      </form>
      {dictated && text.trim() && (
        <p className="vc-chat__dictated">
          <AiLabel text={c.dictatedInfo} lang={lang} />
          <span>{c.dictatedLabel}</span>
        </p>
      )}
    </div>
  );
}
