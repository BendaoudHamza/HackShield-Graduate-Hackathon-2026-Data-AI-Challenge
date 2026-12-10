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

- 17 scénarios, exécutés en **desktop et en mobile** (Pixel 7), soit 34 tests : vue d'ensemble, liste des dossiers, dossier couvert (CLM-SYN-001) avec ses citations, dossier en revue fraude (CLM-SYN-003), dossier inconnu, déclaration (validation, pièce refusée, envoi complet), revue humaine (file prioritaire, demande de pièces, authentification non configurée), API de décision non démarrée, serveur injoignable, labs document et vision, graphe des preuves (dont une citation inventée, qui doit rester visible) et centre de contrôle des agents. Chaque page vérifie aussi l'absence de défilement horizontal.
- L'API est **simulée dans le navigateur** (`e2e/mock-api.ts`) à partir de **vraies réponses** de l'API cœur et du routeur multimodal, enregistrées dans `e2e/fixtures/api.json` pour les 4 dossiers officiels synthétiques. Les tests ne dépendent donc ni de MongoDB ni d'OpenAI, et n'envoient aucune requête hors du navigateur.
- Ils utilisent le Google Chrome installé sur la machine. Pour utiliser le Chromium de Playwright à la place : `npx playwright install chromium`, puis `$env:PW_CHANNEL=""`.
- Le serveur de développement est réutilisé s'il tourne déjà sur le port 3001. Sinon, il est lancé automatiquement.

## Graphe des preuves et centre de contrôle

- **Graphe des preuves** (page d'un dossier, ancre `#graphe`, React Flow 13). Il se lit de gauche à droite : formulaire et pièces, clauses du contrat, signaux de risque, décision. Chaque lien vient d'un champ renvoyé par l'API :
  - `/relations` ;
  - `citations` et `assertions` de la décision ;
  - `evidence_ids` des signaux de fraude ;
  - `fraud_signals` de la décision.

  Un identifiant cité mais absent de l'EvidenceStore apparaît en rouge, avec une alerte : il n'est jamais masqué. Une liste textuelle des liens accompagne le graphe (accessibilité, mobile). La logique est dans `src/lib/evidence-graph.ts` et la disposition est déterministe.
- **Centre de contrôle** (`/command`). Il montre pour chaque agent son dernier état, ses résultats, sa latence médiane, son modèle et son coût (« non calculé » si inconnu), sur les 12 dossiers les plus récents. Il montre aussi la chronologie de chaque exécution. L'actualisation se fait toutes les 3 s si un dossier est en cours, sinon toutes les 15 s. Les agents attendus qui n'ont encore rien envoyé (formulaire, document, vision, audio) sont affichés « aucun événement reçu ».
- Les types de l'API (`src/lib/api/schema.d.ts`) sont régénérés depuis le contrat officiel `docs/openapi.json` du cœur :

```powershell
npx openapi-typescript <chemin vers docs/openapi.json> -o src/lib/api/schema.d.ts
```
