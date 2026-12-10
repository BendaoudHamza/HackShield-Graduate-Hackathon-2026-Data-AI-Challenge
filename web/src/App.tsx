import { Grid, Column, Header, HeaderGlobalBar, HeaderName, SkipToContent } from '@carbon/react';
import { useEffect, useState } from 'react';
import { APP_NAME } from './brand';
import logoWhite from './assets/brand/vericlaim-logo-white.png';
import markWhite from './assets/brand/vericlaim-mark-white.png';
import { CLIENT_TEXTS, SHELL_TEXTS, loadLang, saveLang, type Lang, type Space } from './i18n';
import { href, useRoute } from './router';
import { LanguageToggle, PageFooter, PartnerLogos, SpaceSwitcher } from './components/Shell';
import ClientHome from './pages/ClientHome';
import ClientClaim from './pages/ClientClaim';
import HandlerQueue from './pages/HandlerQueue';
import HandlerClaim from './pages/HandlerClaim';
import AuditClaim from './pages/AuditClaim';
import Evaluation from './pages/Evaluation';
import HowItWorks from './pages/HowItWorks';

const SPACES: Space[] = ['client', 'handler', 'audit'];

// Handler and audit pages are in English; the client pages follow the language toggle.
const SUBNAV: Record<Space, { label: string; parts: string[]; match: (p: string[]) => boolean }[]> = {
  client: [
    { label: 'File a claim', parts: ['client'], match: (p) => p.length <= 1 },
    { label: 'My claim', parts: ['client', 'claim'], match: (p) => p[1] === 'claim' },
  ],
  handler: [{ label: 'Claims queue', parts: ['handler'], match: () => true }],
  audit: [
    { label: 'Claim audit', parts: ['audit'], match: (p) => p.length <= 1 || p[1] === 'claim' },
    { label: 'Evaluation', parts: ['audit', 'evaluation'], match: (p) => p[1] === 'evaluation' },
    { label: 'How it works', parts: ['audit', 'how-it-works'], match: (p) => p[1] === 'how-it-works' },
  ],
};

function lastClientClaim(): string | null {
  try {
    return window.localStorage.getItem('vc.lastClaim');
  } catch {
    return null;
  }
}

function Page({ space, parts, lang }: { space: Space; parts: string[]; lang: Lang }) {
  if (space === 'client') {
    if (parts[1] === 'claim') return <ClientClaim claimRef={parts[2] ?? lastClientClaim()} lang={lang} />;
    return <ClientHome lang={lang} />;
  }
  if (space === 'handler') {
    if (parts[1] === 'claim' && parts[2]) return <HandlerClaim claimRef={parts[2]} />;
    return <HandlerQueue />;
  }
  if (parts[1] === 'evaluation') return <Evaluation />;
  if (parts[1] === 'how-it-works') return <HowItWorks />;
  return <AuditClaim claimRef={parts[1] === 'claim' ? (parts[2] ?? 'PHO-001') : 'PHO-001'} />;
}

export default function App() {
  const parts = useRoute();
  const space: Space = SPACES.find((s) => s === parts[0]) ?? 'client'; // default landing: client space
  const [lang, setLang] = useState<Lang>(loadLang);
  const pageLang = space === 'client' ? lang : 'en';
  const shell = SHELL_TEXTS[lang];

  useEffect(() => {
    document.title = `${shell.pageTitles[space]} · ${APP_NAME}`;
    document.documentElement.lang = pageLang;
  }, [space, pageLang, shell]);

  const subnav =
    space === 'client'
      ? SUBNAV.client.map((item, i) => ({ ...item, label: i === 0 ? CLIENT_TEXTS[lang].fileClaim : CLIENT_TEXTS[lang].myClaim }))
      : SUBNAV[space];

  return (
    <>
      <div lang={lang}>
      <Header aria-label={APP_NAME} className="vc-header">
        <SkipToContent href="#main-content">{shell.skip}</SkipToContent>
        <HeaderName href="#/" prefix="">
          {/* White logo on the AXA-blue header; the V mark alone below 672 px. Alt text from brand.json. */}
          <picture className="vc-header__logo">
            <source media="(max-width: 41.99rem)" srcSet={markWhite} />
            <img src={logoWhite} alt={APP_NAME} />
          </picture>
        </HeaderName>
        <PartnerLogos lang={lang} />
        <HeaderGlobalBar className="vc-header__actions">
          <LanguageToggle
            lang={lang}
            onChange={(next) => {
              setLang(next);
              saveLang(next);
            }}
          />
          <SpaceSwitcher space={space} lang={lang} />
        </HeaderGlobalBar>
      </Header>
      </div>

      <nav className="vc-subnav" aria-label={shell.pageTitles[space]} lang={pageLang}>
        {/* The tabs scroll sideways when they do not fit (phones); they never wrap. */}
        <div className="vc-subnav__tabs">
          {subnav.map((item) => (
            <a key={item.label} href={href(...item.parts)} aria-current={item.match(parts) && parts[0] === space ? 'page' : undefined}>
              {item.label}
            </a>
          ))}
        </div>
        {space !== 'client' && lang === 'fr' && (
          <span className="vc-subnav__note" lang="fr">
            {shell.englishOnly}
          </span>
        )}
      </nav>

      <main id="main-content" className="vc-main" tabIndex={-1} lang={pageLang}>
        <Grid>
          <Column sm={4} md={8} lg={16}>
            <Page space={space} parts={parts[0] === space ? parts : [space]} lang={lang} />
          </Column>
        </Grid>
      </main>

      <PageFooter lang={lang} />
    </>
  );
}
