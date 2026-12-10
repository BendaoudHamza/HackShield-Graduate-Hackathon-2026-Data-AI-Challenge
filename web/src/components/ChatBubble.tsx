// Floating claim assistant of the client pages: a round launcher (bottom right) that opens a chat
// panel (a non-modal dialog; a full-screen sheet on narrow screens). The panel only renders the
// state the API returns; ClientHome owns the shared draft and the form fills in live behind it.
import { Button, IconButton, Tag, Toggletip, ToggletipButton, ToggletipContent } from '@carbon/react';
import { Close, Information, Maximize, Subtract } from '@carbon/icons-react';
import { useEffect, useRef, useState } from 'react';
import markWhite from '../assets/brand/vericlaim-mark-white.png';
import { AiLabel, DemoDataTag } from './common';
import { VoiceStatementRecorder } from './voice';
import { CHAT_TEXTS, CLIENT_TEXTS, dateLang, eurLang, type Lang } from '../i18n';
import type { ChatField, ChatState, Policy } from '../types';
import { ChatPanel, type ChatPanelProps } from '../pages/ChatAssistant';

export type PanelState = 'closed' | 'open' | 'minimised';

const TIP_KEY = 'vc.chatTip';
let tipSeen = false; // also remembered here when sessionStorage is unavailable
let openOnArrival = false; // set by the launcher on other client pages ("Mon dossier")

/** The launcher on another client page asks the declaration page to open the assistant. */
export function requestAssistant(): void {
  openOnArrival = true;
}

/** True once: the declaration page opens the assistant on arrival. */
export function takeAssistantRequest(): boolean {
  const asked = openOnArrival;
  openOnArrival = false;
  return asked;
}

function readTipSeen(): boolean {
  try {
    return tipSeen || window.sessionStorage.getItem(TIP_KEY) === '1';
  } catch {
    return tipSeen;
  }
}

function writeTipSeen(): void {
  tipSeen = true;
  try {
    window.sessionStorage.setItem(TIP_KEY, '1');
  } catch {
    /* storage unavailable: remembered for this page only */
  }
}

const SUMMARY_FIELDS: ChatField[] = [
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

export function shown(lang: Lang, chat: ChatState, field: ChatField, policies: Policy[] = []): string | null {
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
    case 'policy_id':
      if (!d.policy_id) return null;
      if (d.policy_id === 'unknown') return t.policyUnknown;
      return policies.find((p) => p.policy_id === d.policy_id)?.label[lang] ?? d.policy_id;
    default:
      return (d[field] as string | null) || null;
  }
}

/** Compact "Voir ma déclaration" view: each answer, or "à compléter". */
function Summary({ lang, chat, policies }: { lang: Lang; chat: ChatState | null; policies: Policy[] }) {
  const c = CHAT_TEXTS[lang];
  return (
    <dl className="vc-assistant__summary">
      {SUMMARY_FIELDS.map((field) => {
        const value = chat ? shown(lang, chat, field, policies) : null;
        return (
          <div className="vc-assistant__summary-row" key={field}>
            <dt>
              <span>{c.fields[field]}</span>
              {chat?.ai_fields.includes(field) && (
                <span className="vc-draft__ai">
                  <AiLabel text={c.aiFieldText} lang={lang} />
                  <span>{c.aiField}</span>
                </span>
              )}
            </dt>
            <dd>
              {value ? (
                <span className={field === 'description' ? 'vc-draft__text' : undefined}>{value}</span>
              ) : OPTIONAL.includes(field) ? (
                <span className="vc-helper">{c.optional}</span>
              ) : (
                <Tag type="warm-gray" size="sm">
                  {c.toComplete}
                </Tag>
              )}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

/** Round AXA-blue launcher with the white V mark, and a once-per-session tip. */
export function ChatLauncher({
  lang,
  launcherRef,
  hidden,
  inProgress,
  onOpen,
}: {
  lang: Lang;
  launcherRef?: React.RefObject<HTMLButtonElement | null>;
  hidden?: boolean;
  inProgress?: boolean;
  onOpen: () => void;
}) {
  const c = CHAT_TEXTS[lang];
  const [tip, setTip] = useState(() => !readTipSeen());

  useEffect(() => {
    if (!tip) return;
    writeTipSeen();
    const timer = window.setTimeout(() => setTip(false), 10_000);
    return () => window.clearTimeout(timer);
  }, [tip]);

  if (hidden) return null;
  const label = inProgress ? c.launcherResume : c.launcherLabel;
  return (
    <div className="vc-launcher">
      {tip && (
        <div className="vc-launcher__tip" role="status">
          <span>{c.launcherTip}</span>
          <button type="button" className="vc-launcher__tip-close" aria-label={c.launcherTipClose} onClick={() => setTip(false)}>
            <Close size={16} aria-hidden="true" />
          </button>
        </div>
      )}
      <button
        type="button"
        ref={launcherRef}
        className="vc-launcher__button"
        aria-label={label}
        title={label}
        aria-haspopup="dialog"
        onClick={() => {
          setTip(false);
          onOpen();
        }}
      >
        <img src={markWhite} alt="" aria-hidden="true" />
        {inProgress && <span className="vc-launcher__dot" aria-hidden="true" />}
      </button>
    </div>
  );
}

/** The assistant panel: header (title, demo tag, minimise, close), then the chat or the summary. */
export function AssistantPanel({
  lang,
  state,
  chat,
  busy,
  voice,
  audio,
  onAudio,
  onMinimise,
  onExpand,
  onClose,
  onReview,
  panel,
}: {
  lang: Lang;
  state: PanelState;
  chat: ChatState | null;
  busy: boolean;
  voice: boolean;
  audio: { file: File; seconds: number } | null;
  onAudio: (audio: { file: File; seconds: number } | null) => void;
  onMinimise: () => void;
  onExpand: () => void;
  onClose: () => void;
  onReview: () => void;
  panel: Omit<ChatPanelProps, 'lang' | 'chat' | 'busy' | 'voice'>;
}) {
  const c = CHAT_TEXTS[lang];
  const t = CLIENT_TEXTS[lang];
  const [summary, setSummary] = useState(false);
  const root = useRef<HTMLElement>(null);
  const missing = chat?.missing_fields.length ?? 1;
  const answered = !!chat?.transcript.some((m) => m.role === 'client');

  // Focus goes into the panel when it opens (the message box, or the panel itself).
  useEffect(() => {
    if (state !== 'open') return;
    const box = root.current?.querySelector<HTMLElement>('#chat-input') ?? root.current;
    box?.focus();
  }, [state]);

  // Phones: the sheet follows the visual viewport, so the message box stays above the on-screen
  // keyboard (iOS does not shrink the layout viewport when the keyboard opens).
  useEffect(() => {
    const vv = window.visualViewport;
    const el = root.current;
    if (state !== 'open' || !vv || !el) return;
    const fit = () => {
      el.style.setProperty('--vc-vv-h', `${vv.height}px`);
      el.style.setProperty('--vc-vv-top', `${vv.offsetTop}px`);
      el.dataset.short = vv.height < 544 ? 'true' : 'false'; // keyboard up: drop the help line
    };
    fit();
    vv.addEventListener('resize', fit);
    vv.addEventListener('scroll', fit);
    return () => {
      vv.removeEventListener('resize', fit);
      vv.removeEventListener('scroll', fit);
    };
  }, [state]);

  if (state === 'closed') return null;
  const minimised = state === 'minimised';
  return (
    <section
      ref={root}
      className={`vc-assistant${minimised ? ' vc-assistant--minimised' : ''}`}
      role="dialog"
      aria-modal="false"
      aria-labelledby="assistant-title"
      tabIndex={-1}
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          e.stopPropagation();
          onClose();
        }
      }}
    >
      <header className="vc-assistant__header">
        <h2 id="assistant-title" className="vc-assistant__title">
          {c.chatTitle}
        </h2>
        <DemoDataTag text={t.demoData} />
        {answered && !minimised && (
          <Toggletip align="bottom" className="vc-assistant__info">
            <ToggletipButton label={c.aboutAssistant}>
              <Information />
            </ToggletipButton>
            <ToggletipContent>
              <p>{c.chatHelp}</p>
            </ToggletipContent>
          </Toggletip>
        )}
        <span className="vc-assistant__actions">
          {minimised ? (
            <IconButton kind="ghost" size="sm" label={c.panelExpand} onClick={onExpand} align="top-end">
              <Maximize />
            </IconButton>
          ) : (
            <IconButton kind="ghost" size="sm" label={c.panelMinimise} onClick={onMinimise} align="bottom-end">
              <Subtract />
            </IconButton>
          )}
          <IconButton kind="ghost" size="sm" label={c.panelClose} onClick={onClose} align={minimised ? 'top-end' : 'bottom-end'}>
            <Close />
          </IconButton>
        </span>
      </header>
      {!minimised && (
        <div className="vc-assistant__body">
          {summary ? (
            <div className="vc-assistant__summary-wrap">
              <h3 className="vc-assistant__subtitle">{c.cardTitle}</h3>
              <Summary lang={lang} chat={chat} policies={panel.policies} />
              {voice && <VoiceStatementRecorder lang={lang} audio={audio} onChange={onAudio} />}
            </div>
          ) : (
            <ChatPanel lang={lang} chat={chat} busy={busy} voice={voice} {...panel} />
          )}
          <div className="vc-assistant__footer">
            <Button kind="ghost" size="sm" onClick={() => setSummary((s) => !s)} aria-pressed={summary}>
              {summary ? c.backToChat : c.showSummary}
            </Button>
            <Button kind="primary" size="sm" onClick={onReview} disabled={!chat || missing > 0 || busy}>
              {c.check}
            </Button>
          </div>
          <p className="vc-helper vc-assistant__note">{missing > 0 && chat ? c.missing(missing) : c.checkShort}</p>
        </div>
      )}
    </section>
  );
}
