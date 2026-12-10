// Chat assistant of the client space: the conversation (ChatPanel) and the live claim card
// (DraftCard). Both only render the state the API returns; ClientHome owns the shared draft.
import {
  Button,
  InlineLoading,
  InlineNotification,
  Select,
  SelectItem,
  Tag,
  TextArea,
  TextInput,
} from '@carbon/react';
import { Document, Edit, Image as ImageIcon, Send, TrashCan, Upload } from '@carbon/icons-react';
import { useEffect, useRef, useState } from 'react';
import { AiLabel, DemoDataTag } from '../components/common';
import { MicButton } from '../components/voice';
import { CHAT_TEXTS, CLIENT_TEXTS, dateLang, eurLang, type Lang } from '../i18n';
import type { ChatField, ChatState, Policy } from '../types';
import { INCIDENT_TYPES, MAX_PHOTOS, PHOTO_EXT, QUOTE_EXT } from './claimDraft';

const CARD_FIELDS: ChatField[] = [
  'policy_id',
  'incident_date',
  'description',
  'incident_type',
  'damaged_parts',
  'declared_amount',
  'photos',
  'quote',
];
const OPTIONAL: ChatField[] = ['damaged_parts', 'photos', 'quote'];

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
}: {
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
}) {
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

  return (
    <section className="vc-card vc-card--accent vc-chat" aria-labelledby="chat-title">
      <div className="vc-spread" style={{ marginBottom: '0.5rem' }}>
        <h2 className="vc-section-title" id="chat-title" style={{ margin: 0 }}>
          {c.chatTitle}
        </h2>
        <DemoDataTag text={t.demoData} />
      </div>
      <p className="vc-helper" style={{ marginBottom: '1rem' }}>
        {c.chatHelp}
      </p>

      <ol className="vc-chat__log" ref={logRef} role="log" aria-live="polite" aria-label={c.log} tabIndex={0}>
        {(chat?.transcript ?? []).map((m, i) =>
          m.kind === 'message' ? (
            <li key={i} className={`vc-bubble vc-bubble--${m.role}`}>
              <span className="vc-bubble__who">{m.role === 'client' ? c.you : c.assistantName}</span>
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

      {chat && chat.quick_replies.length > 0 && (
        <div className="vc-chat__quick" role="group" aria-label={c.quickReplies}>
          {chat.quick_replies.map((q) => (
            <Button key={q} kind="tertiary" size="sm" onClick={() => send(q)} disabled={busy}>
              {q}
            </Button>
          ))}
        </div>
      )}

      {slot === 'photos' && (
        <div className="vc-chat__files">
          <Button kind="tertiary" size="md" renderIcon={Upload} onClick={() => photoInput.current?.click()} disabled={busy || photos >= MAX_PHOTOS}>
            {c.addPhoto}
          </Button>
          <Button kind="ghost" size="md" renderIcon={ImageIcon} onClick={onDemoPhoto} disabled={busy || photos >= MAX_PHOTOS}>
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
        </div>
      )}
      {slot === 'quote' && (
        <div className="vc-chat__files">
          <Button kind="tertiary" size="md" renderIcon={Upload} onClick={() => quoteInput.current?.click()} disabled={busy}>
            {c.addQuote}
          </Button>
          <Button kind="ghost" size="md" renderIcon={Document} onClick={onDemoQuote} disabled={busy}>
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
          placeholder={c.inputPlaceholder}
          maxCount={1000}
          enableCounter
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
        <Button type="submit" kind="primary" size="md" renderIcon={Send} disabled={busy || listening || !text.trim() || !chat}>
          {c.reply}
        </Button>
      </form>
      {dictated && text.trim() && (
        <p className="vc-chat__dictated">
          <AiLabel text={c.dictatedInfo} lang={lang} />
          <span>{c.dictatedLabel}</span>
        </p>
      )}
    </section>
  );
}

function shown(lang: Lang, chat: ChatState, field: ChatField): string | null {
  const d = chat.draft;
  const t = CLIENT_TEXTS[lang];
  const c = CHAT_TEXTS[lang];
  switch (field) {
    case 'incident_date':
      return d.incident_date ? dateLang(d.incident_date, lang) : null;
    case 'incident_type':
      return d.incident_type ? (t.types[d.incident_type] ?? d.incident_type) : null;
    case 'declared_amount':
      return d.declared_amount === null ? null : eurLang(d.declared_amount, lang);
    case 'damaged_parts':
      return d.damaged_parts.length ? d.damaged_parts.map((p) => c.parts[p] ?? p).join(', ') : null;
    case 'photos':
      return d.photos.length ? d.photos.join(', ') : null;
    default:
      return (d[field] as string | null) || null;
  }
}

function editValue(lang: Lang, chat: ChatState, field: ChatField): string {
  const d = chat.draft;
  if (field === 'incident_date' && d.incident_date) {
    const [y, m, day] = d.incident_date.split('-');
    return `${day}/${m}/${y}`;
  }
  if (field === 'damaged_parts') return d.damaged_parts.map((p) => CHAT_TEXTS[lang].parts[p] ?? p).join(', ');
  if (field === 'declared_amount') return d.declared_amount === null ? '' : String(d.declared_amount);
  return (d[field] as string | null) ?? '';
}

function FieldEditor({
  lang,
  field,
  initial,
  policies,
  busy,
  onSave,
  onCancel,
}: {
  lang: Lang;
  field: ChatField;
  initial: string;
  policies: Policy[];
  busy: boolean;
  onSave: (value: string) => Promise<string | null>;
  onCancel: () => void;
}) {
  const c = CHAT_TEXTS[lang];
  const t = CLIENT_TEXTS[lang];
  const [value, setValue] = useState(initial);
  const [invalid, setInvalid] = useState<string | null>(null);
  const id = `draft-edit-${field}`;
  const label = c.fields[field];
  const common = { id, labelText: label, invalid: !!invalid, invalidText: invalid ?? undefined };

  const save = async () => {
    setInvalid(await onSave(value));
  };

  return (
    <div className="vc-draft__editor">
      {field === 'policy_id' ? (
        <Select {...common} value={value} onChange={(e) => setValue(e.target.value)}>
          <SelectItem value="" text={t.policyChoose} />
          {policies.map((p) => (
            <SelectItem key={p.policy_id} value={p.policy_id} text={`${p.policy_id} ${t.demoSuffix}`} />
          ))}
        </Select>
      ) : field === 'incident_type' ? (
        <Select {...common} value={value} onChange={(e) => setValue(e.target.value)}>
          <SelectItem value="" text={t.typeChoose} />
          {INCIDENT_TYPES.map((v) => (
            <SelectItem key={v} value={v} text={t.types[v]} />
          ))}
        </Select>
      ) : field === 'description' ? (
        <TextArea {...common} rows={4} maxCount={2000} enableCounter value={value} onChange={(e) => setValue(e.target.value)} />
      ) : (
        <TextInput {...common} helperText={c.hints[field]} value={value} onChange={(e) => setValue(e.target.value)} autoComplete="off" />
      )}
      <div className="vc-row" style={{ marginTop: '0.5rem' }}>
        <Button size="sm" kind="primary" onClick={save} disabled={busy}>
          {c.save}
        </Button>
        <Button size="sm" kind="ghost" onClick={onCancel} disabled={busy}>
          {c.cancel}
        </Button>
      </div>
    </div>
  );
}

export function DraftCard({
  lang,
  chat,
  busy,
  policies,
  onEdit,
  onReview,
}: {
  lang: Lang;
  chat: ChatState | null;
  busy: boolean;
  policies: Policy[];
  onEdit: (field: ChatField, value: string | null) => Promise<ChatState | null>;
  onReview: () => void;
}) {
  const c = CHAT_TEXTS[lang];
  const [editing, setEditing] = useState<ChatField | null>(null);
  const missing = chat?.missing_fields ?? CARD_FIELDS.filter((f) => !OPTIONAL.includes(f));

  return (
    <section className="vc-card vc-draft" aria-labelledby="draft-title">
      <h2 className="vc-section-title" id="draft-title">
        {c.cardTitle}
      </h2>
      <p className="vc-helper" style={{ marginBottom: '1rem' }}>
        {c.cardHelp}
      </p>
      <dl className="vc-draft__list">
        {CARD_FIELDS.map((field) => {
          const value = chat ? shown(lang, chat, field) : null;
          const isFile = field === 'photos' || field === 'quote';
          const label = c.fields[field];
          return (
            <div className="vc-draft__row" key={field}>
              <dt>
                <span>{label}</span>
                {chat?.ai_fields.includes(field) && (
                  <span className="vc-draft__ai">
                    <AiLabel text={c.aiFieldText} lang={lang} />
                    <span>{c.aiField}</span>
                  </span>
                )}
              </dt>
              <dd>
                {editing === field && chat ? (
                  <FieldEditor
                    lang={lang}
                    field={field}
                    initial={editValue(lang, chat, field)}
                    policies={policies}
                    busy={busy}
                    onCancel={() => setEditing(null)}
                    onSave={async (v) => {
                      const state = await onEdit(field, v);
                      if (state && !state.error) {
                        setEditing(null);
                        return null;
                      }
                      return state?.reply ?? c.chatError;
                    }}
                  />
                ) : (
                  <div className="vc-draft__value">
                    {value ? (
                      <span className={field === 'description' ? 'vc-draft__text' : undefined}>{value}</span>
                    ) : OPTIONAL.includes(field) ? (
                      <span className="vc-helper">{c.optional}</span>
                    ) : (
                      <Tag type="warm-gray" size="sm">
                        {c.toComplete}
                      </Tag>
                    )}
                    {chat && !isFile && (
                      <Button
                        kind="ghost"
                        size="sm"
                        renderIcon={Edit}
                        iconDescription={c.editField(label)}
                        aria-label={c.editField(label)}
                        onClick={() => setEditing(field)}
                        disabled={busy}
                      >
                        {c.edit}
                      </Button>
                    )}
                    {chat && isFile && value && (
                      <Button
                        kind="ghost"
                        size="sm"
                        renderIcon={TrashCan}
                        aria-label={c.removeFiles(label)}
                        onClick={() => onEdit(field, null)}
                        disabled={busy}
                      >
                        {c.remove}
                      </Button>
                    )}
                  </div>
                )}
              </dd>
            </div>
          );
        })}
      </dl>
      {missing.length > 0 && <p className="vc-helper vc-draft__missing">{c.missing(missing.length)}</p>}
      <Button kind="primary" onClick={onReview} disabled={!chat || missing.length > 0 || busy} className="vc-draft__send">
        {c.check}
      </Button>
      <p className="vc-helper" style={{ marginTop: '0.5rem' }}>
        {c.checkHelp}
      </p>
    </section>
  );
}
