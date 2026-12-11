# VeriClaim customer portal

Next.js 16 + Tailwind 4. A 5-step claim form: policy and accident, what happened (text or voice),
3 guided photos, documents, then the sent claim with its reference.

Each file is sent to the backend (`POST /files/check`) as soon as it is added, so a dark photo or an
unreadable document is shown before the claim is sent. Text fields are saved in the browser as a draft.

```bash
npm install
npm run dev        # http://localhost:3000, needs the backend on http://localhost:8000
```

Set `NEXT_PUBLIC_API_URL` to use another backend address.

```text
src/app/page.tsx              the page
src/portal/wizard.tsx         steps, sidebar, footer, sending
src/portal/step-*.tsx         one file per step
src/portal/api.ts             backend calls
```

## Insurer workspace (/admin)

http://localhost:3000/admin opens on three role buttons: Claims handler, Fraud analyst, Admin. There is no
password: the role is kept in the browser and sent to the API, which accepts actions from the Admin role only.

| Page | What it shows |
|---|---|
| `/admin/claims` | every claim, newest first, with its step 1 check and what each agent did (a claims handler starts on "Human review") |
| `/admin/claims/<id>` | what was declared, the step 1 check, the policy, each photo with the damage boxes drawn on it ("dent · right fender · 0.92"), what was read in each document, every evidence record and agent run; Admin: re-run an agent |
| `/admin/policies` | the policies; Admin: add one |
| `/admin/contract` | the general conditions, version by version, clause by clause; Admin: upload a Markdown version |
| `/admin/operations` | runs, failures and time per agent; Admin: reset the demo data |

The decision, the fraud score, the consistency table, the review actions and the letters come with the arbiter
(spec 002, phase B).

```text
src/app/admin/*               the routes (each renders one component below)
src/admin/shell.tsx           header and the role's menu; browser-only (the role is in localStorage)
src/admin/role.ts             the three roles and the saved choice
src/admin/api.ts              /admin calls, with the X-VeriClaim-Role header
src/admin/*-page.tsx, claims-list.tsx, photo-evidence.tsx   the pages
```
