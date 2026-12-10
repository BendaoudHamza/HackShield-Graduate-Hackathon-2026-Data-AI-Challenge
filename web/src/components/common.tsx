import { InlineNotification, Loading, Tag } from '@carbon/react';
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
