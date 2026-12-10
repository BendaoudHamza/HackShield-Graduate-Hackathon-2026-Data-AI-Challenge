This is a [Next.js](https://nextjs.org) project bootstrapped with [`create-next-app`](https://nextjs.org/docs/app/api-reference/cli/create-next-app).

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Deploy on Vercel

The easiest way to deploy your Next.js app is to use the [Vercel Platform](https://vercel.com/new?utm_medium=default-template&filter=next.js&utm_source=create-next-app&utm_campaign=create-next-app-readme) from the creators of Next.js.

Check out our [Next.js deployment documentation](https://nextjs.org/docs/app/building-your-application/deploying) for more details.

## Tests de bout en bout (Playwright)

```powershell
npm run test:e2e
```

- 14 scénarios, exécutés en **desktop et en mobile** (Pixel 7), soit 28 tests : vue d'ensemble, liste des dossiers, dossier couvert (CLM-SYN-001) avec ses citations, dossier en revue fraude (CLM-SYN-003), dossier inconnu, déclaration (validation, pièce refusée, envoi complet), revue humaine (file prioritaire, demande de pièces, authentification non configurée), API de décision non démarrée, serveur injoignable, labs document et vision. Chaque page vérifie aussi l'absence de défilement horizontal.
- L'API est **simulée dans le navigateur** (`e2e/mock-api.ts`) à partir de **vraies réponses** de l'API cœur et du routeur multimodal, enregistrées dans `e2e/fixtures/api.json` pour les 4 dossiers officiels synthétiques. Les tests ne dépendent donc ni de MongoDB ni d'OpenAI, et n'envoient aucune requête hors du navigateur.
- Ils utilisent le Google Chrome installé sur la machine. Pour utiliser le Chromium de Playwright à la place : `npx playwright install chromium`, puis `$env:PW_CHANNEL=""`.
- Le serveur de développement est réutilisé s'il tourne déjà sur le port 3001. Sinon, il est lancé automatiquement.
