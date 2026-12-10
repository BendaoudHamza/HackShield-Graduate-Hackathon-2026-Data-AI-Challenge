// Chat assistant of the client space: the conversation (messages, quick replies, files, microphone).
// It only renders the state the API returns; ClientHome owns the shared draft and the floating panel
// around it is components/ChatBubble.tsx.
import { Button, ComboBox, IconButton, InlineLoading, InlineNotification, TextInput } from '@carbon/react';
import { Document, Image as ImageIcon, Send, Upload } from '@carbon/icons-react';
import { useEffect, useRef, useState } from 'react';
import { AiLabel } from '../components/common';
import { MicButton } from '../components/voice';
import { CHAT_TEXTS, CLIENT_TEXTS, type Lang } from '../i18n';
import { policyPick, type PickItem } from '../components/policyPick';
import type { ChatState, Policy } from '../types';
import { MAX_PHOTOS, PHOTO_EXT, QUOTE_EXT } from './claimDraft';

/** Up to this many suggested answers are buttons; a longer list is one picker with a Confirm button. */
export const MAX_REPLY_BUTTONS = 4;

/**
 * A long list of suggested answers (the 7 demo policies, the damaged parts) as one type-ahead
 * ComboBox and a Confirm button. Typing a value that is not in the list still works: it is sent
 * as typed and the conversation checks it like any other answer.
 */
function AnswerPicker({
  lang,
  slot,
  options,
  notes,
  initial,
  busy,
  onPick,
}: {
  lang: Lang;
  slot: string;
  options: string[];
  notes: Record<string, string>;
  initial: string | null;
  busy: boolean;
  onPick: (value: string) => void;
}) {
  const c = CHAT_TEXTS[lang];
  const isPolicy = slot === 'policy_id';
  const start = initial && options.includes(initial) ? initial : null;
  const [value, setValue] = useState(start ?? '');
  const answer = value.trim();
  return (
    <form
      className="vc-chat__pick"
      onSubmit={(e) => {
        e.preventDefault();
        if (answer && !busy) onPick(answer);
      }}
    >
      <ComboBox<string>
        id={`chat-pick-${slot}`}
        size="sm"
        direction="top"
        titleText={isPolicy ? c.pickPolicy : c.pickAnswer}
        placeholder={isPolicy ? c.pickPolicyPlaceholder : c.pickPlaceholder}
        items={options}
        initialSelectedItem={start ?? undefined}
        itemToString={(item) => item ?? ''}
        itemToElement={(item) => (
          <span className="vc-chat__pick-item">
            <span>{item}</span>
            {notes[item] && <span className="vc-chat__pick-note">{notes[item]}</span>}
          </span>
        )}
        shouldFilterItem={({ item, inputValue }) =>
          !inputValue ||
          options.includes(inputValue) ||
          item.toLowerCase().includes(inputValue.toLowerCase()) ||
          (notes[item] ?? '').toLowerCase().includes(inputValue.toLowerCase()) // "réf. POL-…"
        }
        allowCustomValue
        onChange={({ selectedItem }) => {
          if (selectedItem) setValue(selectedItem);
        }}
        onInputChange={(text) => setValue(text)}
        disabled={busy}
      />
      <Button type="submit" kind="primary" size="sm" disabled={busy || !answer}>
        {c.confirm}
      </Button>
    </form>
  );
}

/**
 * The policy question as one picker, like the form's (components/policyPick.tsx): grouped by formula,
 * "Contrat auto n° 1" + deductible, reference in grey. Confirm sends the policy's name ("Tous risques ·
 * Contrat auto n° 1"); the chat reads it, a number ("1") or a reference back to the POL-* reference.
 */
function PolicyAnswerPicker({
  lang,
  policies,
  initial,
  busy,
  onPick,
}: {
  lang: Lang;
  policies: Policy[];
  initial: string;
  busy: boolean;
  onPick: (text: string) => void;
}) {
  const c = CHAT_TEXTS[lang];
  const pick = policyPick(policies, lang, null);
  const start = pick.itemFor(initial);
  const [value, setValue] = useState(start ? start.value : '');
  const answer = (pick.itemFor(value) ? pick.toString(pick.itemFor(value)) : value).trim();
  return (
    <form
      className="vc-chat__pick"
      onSubmit={(e) => {
        e.preventDefault();
        if (answer && !busy) onPick(answer);
      }}
    >
      <ComboBox<PickItem>
        id="chat-pick-policy_id"
        size="sm"
        direction="top"
        titleText={c.pickPolicy}
        placeholder={c.pickPolicyPlaceholder}
        items={pick.items}
        initialSelectedItem={start}
        itemToString={pick.toString}
        itemToElement={pick.toElement}
        shouldFilterItem={({ item, inputValue }) => pick.matches(item, inputValue ?? '')}
        allowCustomValue
        onChange={({ selectedItem }) => {
          if (selectedItem && !selectedItem.disabled) setValue(selectedItem.value);
        }}
        onInputChange={(text) => setValue(pick.valueFor(text))}
        disabled={busy}
      />
      <Button type="submit" kind="primary" size="sm" disabled={busy || !answer}>
        {c.confirm}
      </Button>
    </form>
  );
}

export interface ChatPanelProps {
  lang: Lang;
  chat: ChatState | null;
  busy: boolean;
  error: string | null;
  demoPhotoMissing: boolean;
  voice: boolean;
  /** The demo policies (for the plain descriptions in the policy picker). */
  policies: Policy[];
  /** The policy already chosen in the form, pre-selected in the picker. */
  defaultPolicy: string;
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
  policies,
  defaultPolicy,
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
  const replies = chat?.quick_replies ?? [];
  const picker = replies.length > MAX_REPLY_BUTTONS; // a long list: one picker instead of the buttons
  const buttons = picker ? [] : replies;
  const hasActions = !!chat && (buttons.length > 0 || slot === 'photos' || slot === 'quote');
  // Policies are offered by their name ("Tous risques · Contrat auto n° 1"), the reference in grey;
  // the API reads the picked name, the number alone ("1") or the reference.
  const policyName = (id: string) => policies.find((p) => p.policy_id === id)?.label[lang] ?? id;
  const notes: Record<string, string> =
    slot === 'policy_id' ? Object.fromEntries(policies.map((p) => [p.label[lang] ?? p.policy_id, t.policyRef(p.policy_id)])) : {};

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

      {chat && picker && slot === 'policy_id' && policies.length > 0 && (
        <PolicyAnswerPicker
          key={`${slot}-${count}`}
          lang={lang}
          policies={policies}
          initial={defaultPolicy}
          busy={busy}
          onPick={(v) => send(v)}
        />
      )}
      {chat && picker && !(slot === 'policy_id' && policies.length > 0) && (
        <AnswerPicker
          key={`${slot}-${count}`}
          lang={lang}
          slot={slot ?? ''}
          options={replies}
          notes={notes}
          initial={slot === 'policy_id' ? policyName(defaultPolicy) : null}
          busy={busy}
          onPick={(v) => send(v)}
        />
      )}
      {hasActions && (
        <div className="vc-chat__quick" role="group" aria-label={c.quickReplies}>
          {buttons.map((q) => (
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
