import {
  AILabel,
  AILabelContent,
  InlineNotification,
  Loading,
  Tag,
  Toggletip,
  ToggletipButton,
  ToggletipContent,
} from '@carbon/react';
import { Information } from '@carbon/icons-react';
import type { ReactNode } from 'react';

export function DemoDataTag({ text = 'Demo data' }: { text?: string }) {
  return (
    <Tag type="cool-gray" size="sm">
      {text}
    </Tag>
  );
}

export function ProcessedLocally({ text }: { text?: string }) {
  return (
    <p className="vc-notice">
      <Information size={16} aria-hidden="true" />
      <span>{text ?? 'Your files are processed locally in this prototype. Demo data only.'}</span>
    </p>
  );
}

export function LoadingBlock({ label }: { label: string }) {
  return (
    <div className="vc-row" role="status" aria-live="polite" style={{ padding: '2rem 0' }}>
      <Loading small withOverlay={false} description={label} />
      <span>{label}</span>
    </div>
  );
}

export function ErrorBlock({ message, title = 'Something went wrong' }: { message: string; title?: string }) {
  return (
    <InlineNotification kind="error" title={title} subtitle={message} hideCloseButton lowContrast role="alert" />
  );
}

export function PageHeading({
  children,
  headingRef,
}: {
  children: ReactNode;
  headingRef?: React.RefObject<HTMLHeadingElement | null>;
}) {
  return (
    <h1 className="vc-page-title" tabIndex={-1} ref={headingRef}>
      {children}
    </h1>
  );
}

/** A small "i" button that opens a short explanation (click or keyboard, works on touch screens). */
export function InfoTip({ text, label, align = 'bottom' }: { text: string; label: string; align?: 'top' | 'bottom' }) {
  return (
    <Toggletip align={align} autoAlign className="vc-infotip">
      <ToggletipButton label={label}>
        <Information size={16} />
      </ToggletipButton>
      <ToggletipContent>
        <p>{text}</p>
      </ToggletipContent>
    </Toggletip>
  );
}

/**
 * Carbon AI label: only where an AI model produced the content next to it (photo detection, a letter
 * rewritten by the optional language model). Never on the decision itself, which comes from rules.
 */
export function AiLabel({ text, lang = 'en', title }: { text: string; lang?: 'en' | 'fr'; title?: string }) {
  const ai = lang === 'fr' ? 'IA' : 'AI';
  return (
    <AILabel
      autoAlign
      size="xs"
      aiText={ai}
      aria-label={lang === 'fr' ? 'IA : afficher les informations' : 'AI: show information'}
      className="vc-ai-label"
    >
      <AILabelContent>
        <div className="vc-ai-label__content" lang={lang}>
          <p className="vc-ai-label__kicker">{ai}</p>
          {title && <p className="vc-ai-label__title">{title}</p>}
          <p>{text}</p>
        </div>
      </AILabelContent>
    </AILabel>
  );
}

/**
 * Wide content (tables, code) that scrolls sideways inside its own box, never the page. Shadows at the
 * edges show there is more; on phones a one-line hint says so. Focusable so keyboards can scroll it.
 */
export function ScrollBox({ label, hint = 'Swipe sideways to see every column.', children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <>
      <div className="vc-scroll-x" role="region" aria-label={label} tabIndex={0}>
        {children}
      </div>
      <p className="vc-scroll-x__hint" aria-hidden="true">
        {hint}
      </p>
    </>
  );
}
