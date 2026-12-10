import { ContentSwitcher, Grid, Column, Header, HeaderName, SkipToContent, Switch } from '@carbon/react';
import { useEffect } from 'react';
import { href, navigate, useRoute } from './router';
import ClientHome from './pages/ClientHome';
import ClientClaim from './pages/ClientClaim';
import HandlerQueue from './pages/HandlerQueue';
import HandlerClaim from './pages/HandlerClaim';
import AuditClaim from './pages/AuditClaim';
import Evaluation from './pages/Evaluation';
import HowItWorks from './pages/HowItWorks';

type Role = 'client' | 'handler' | 'audit';
const ROLES: { id: Role; label: string }[] = [
  { id: 'client', label: 'Client' },
  { id: 'handler', label: 'Claims handler' },
  { id: 'audit', label: 'Technical audit' },
];

const SUBNAV: Record<Role, { label: string; parts: string[]; match: (p: string[]) => boolean }[]> = {
  client: [
    { label: 'File a claim', parts: ['client'], match: (p) => p.length <= 1 },
    { label: 'My claim', parts: ['client', 'claim'], match: (p) => p[1] === 'claim' },
  ],
  handler: [{ label: 'Claims queue', parts: ['handler'], match: (p) => p.length <= 1 }],
  audit: [
    { label: 'Claim audit', parts: ['audit'], match: (p) => p.length <= 1 || p[1] === 'claim' },
    { label: 'Evaluation', parts: ['audit', 'evaluation'], match: (p) => p[1] === 'evaluation' },
    { label: 'How it works', parts: ['audit', 'how-it-works'], match: (p) => p[1] === 'how-it-works' },
  ],
};

const TITLES: Record<Role, string> = {
  client: 'Client portal',
  handler: 'Claims handler workspace',
  audit: 'Technical audit',
};

function lastClientClaim(): string | null {
  try {
    return window.localStorage.getItem('vc.lastClaim');
  } catch {
    return null;
  }
}

function Page({ role, parts }: { role: Role; parts: string[] }) {
  if (role === 'client') {
    if (parts[1] === 'claim') return <ClientClaim claimRef={parts[2] ?? lastClientClaim()} />;
    return <ClientHome />;
  }
  if (role === 'handler') {
    if (parts[1] === 'claim' && parts[2]) return <HandlerClaim claimRef={parts[2]} />;
    return <HandlerQueue />;
  }
  if (parts[1] === 'evaluation') return <Evaluation />;
  if (parts[1] === 'how-it-works') return <HowItWorks />;
  return <AuditClaim claimRef={parts[1] === 'claim' ? (parts[2] ?? 'PHO-001') : 'PHO-001'} />;
}

export default function App() {
  const parts = useRoute();
  const role: Role = (ROLES.find((r) => r.id === parts[0])?.id ?? 'client') as Role;
  const roleIndex = ROLES.findIndex((r) => r.id === role);

  useEffect(() => {
    document.title = `${TITLES[role]} · VeriClaim prototype`;
  }, [role]);

  return (
    <>
      <Header aria-label="VeriClaim prototype" className="vc-header">
        <SkipToContent href="#main-content" />
        <HeaderName href="#/" prefix="">
          <span className="vc-header__name">VeriClaim</span>
        </HeaderName>
        <span className="vc-header__subtitle">Prototype · AXA HackShield Challenge 2026 · team Exit code</span>
      </Header>

      <div className="vc-rolebar">
        <span className="vc-rolebar__label" id="role-label">
          View as
        </span>
        <div className="vc-rolebar__switcher">
          <ContentSwitcher
            aria-labelledby="role-label"
            selectedIndex={roleIndex}
            size="md"
            onChange={(e: { index?: number; name?: string | number }) => {
              const next = ROLES[e.index ?? 0];
              if (next && next.id !== role) navigate(next.id);
            }}
          >
            {ROLES.map((r) => (
              <Switch key={r.id} name={r.id} text={r.label} />
            ))}
          </ContentSwitcher>
        </div>
        <span className="vc-rolebar__note">Demo only: there is no real login. Every view uses demo data.</span>
      </div>

      <nav className="vc-subnav" aria-label={`${TITLES[role]} pages`}>
        {SUBNAV[role].map((item) => (
          <a key={item.label} href={href(...item.parts)} aria-current={item.match(parts.slice(0)) && parts[0] === role ? 'page' : undefined}>
            {item.label}
          </a>
        ))}
      </nav>

      <main id="main-content" className="vc-main" tabIndex={-1}>
        <Grid>
          <Column sm={4} md={8} lg={16}>
            <Page role={role} parts={parts[0] === role ? parts : [role]} />
          </Column>
        </Grid>
      </main>

      <footer className="vc-footer">
        VeriClaim is a student prototype built for the AXA HackShield Challenge 2026 by team Exit code. It is not an
        AXA product and makes no real decisions. Every claim shown is demo data.
      </footer>
    </>
  );
}
