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
