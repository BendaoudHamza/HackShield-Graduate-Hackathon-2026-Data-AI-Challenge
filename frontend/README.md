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

- 26 scénarios, exécutés en **desktop et en mobile** (Pixel 7), soit 52 tests : vue d'ensemble, liste des dossiers, dossier couvert (CLM-SYN-001) avec ses citations, dossier en revue fraude (CLM-SYN-003), dossier inconnu, déclaration (validation, pièce refusée, envoi complet), revue humaine (file prioritaire, demande de pièces, authentification non configurée), API de décision non démarrée, serveur injoignable, labs document et vision, graphe des preuves (dont une citation inventée, qui doit rester visible), centre de contrôle des agents, signaux de risque, décision détaillée, laboratoire d'évaluation, règles de traduction et analyse vocale. Chaque page vérifie aussi l'absence de défilement horizontal.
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

## Revue humaine : jeton côté serveur

Les routes `/api/v1/reviews/*` de l'API cœur exigent `x-review-token` et `x-reviewer-id`. Elles passent par un proxy côté serveur (`src/app/api/v1/reviews/[...path]/route.ts`) qui :

- ajoute le jeton, que le navigateur ne voit jamais ;
- **impose** l'identité du gestionnaire, dans l'en-tête et dans le corps de la requête. Un navigateur ne peut donc pas agir sous une autre identité ;
- ne relaie que les 4 routes de revue du contrat.

Les autres routes `/api/v1/*` restent servies par la réécriture `fallback` de `next.config.ts`. Ce mode est nécessaire : une réécriture déclarée en tableau passerait avant les routes dynamiques, donc avant le proxy.

Configuration locale, dans `frontend/.env.local` (fichier ignoré par git) :

```
REVIEW_API_TOKEN=<même valeur que REVIEW_API_TOKEN dans le .env de l'API>
# REVIEWER_ID=reviewer-demo   (identité de démonstration convenue, valeur par défaut)
```

Sans jeton, la page de revue l'indique et désactive l'enregistrement des actions.

## Signaux de risque et décision détaillée

- **Signaux de risque** (`/fraud`). La page montre la répartition des dossiers par niveau de risque (élevé, moyen, faible, non évaluable) et les dossiers triés par indicateur. Pour chaque dossier, elle détaille les signaux : libellé, contribution, règle déterministe ou estimation, et preuves cliquables. Un dossier sans assez de preuves est affiché « non évaluable », avec le motif d'origine du moteur. Un rappel permanent indique qu'un indicateur élevé n'est jamais une fraude établie.
- **Décision détaillée** (`/claims/<id>/decision`). La page présente :
  - le verdict ;
  - le calcul du montant : montant déclaré, montant du devis et montant éligible, chacun avec sa preuve, ainsi que l'écart affiché comme une soustraction de valeurs réelles ;
  - le raisonnement, affirmation par affirmation ;
  - le **contrôle des citations** : chaque citation est recherchée dans l'EvidenceStore et dans les clauses, et une citation introuvable est signalée ;
  - le texte intégral des clauses appliquées ;
  - l'indicateur de risque.

  Si le montant éligible dépend du devis alors que la décision ne le cite pas, la page l'indique. C'est le cas aujourd'hui de CLM-SYN-001.

## Laboratoire d'évaluation

`/lab/evaluation` réunit toutes les mesures réellement exécutées, chacune avec son protocole et ses limites :

- **Décision et routage** : `GET /api/v1/evaluation/metrics` du cœur, sur les 4 dossiers officiels. Ces dossiers étaient connus pendant le développement : ce n'est pas un jeu de test indépendant.
- **OCR** : corpus de réglage et corpus de contrôle, avec le détail par dégradation.
- **Vision sur VehiDE** : 300 photos réelles. Le résumé seul est exposé par `measurements`, sans aucune ligne par image.
- **Stabilité de la vision** : appel unique comparé à l'option 1 votée.
- **Ce qui n'est pas mesuré.**

Rien n'est recalculé ni estimé. Si un fichier de résultats manque, la page le dit.

## Interface en français

L'API cœur renvoie certains textes en anglais : preuves, décision, assertions, incohérences, signaux, lettres et clauses. La décision prise avec l'équipe cœur est d'afficher une interface entièrement en français, tout en conservant les valeurs techniques du contrat et les citations d'origine. Le module `src/lib/fr.ts` et le composant `FrText` appliquent les règles suivantes :

- seules les phrases et les motifs connus sont traduits (« Declared amount is 9800 EUR. » devient « Montant déclaré : 9 800 €. ») ;
- un texte n'est traduit que si **toutes** ses phrases sont connues. Sinon, il reste tel quel : jamais de traduction partielle ni devinée ;
- le texte d'origine reste disponible en infobulle. Pour les **clauses du contrat**, qui sont des citations, il est affiché sous la traduction ;
- les identifiants (`ev-…`, `C-01`), les références de source (`repair-estimate.txt#…`), les codes et les valeurs d'énumération ne sont jamais traduits.

Pour une nouvelle phrase du moteur, ajoutez-la à `SENTENCES` ou à `PATTERNS` dans `src/lib/fr.ts`.
