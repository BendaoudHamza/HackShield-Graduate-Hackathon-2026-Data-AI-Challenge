# Local motor claims portals

From the repository root, run the following with Make and Docker Compose installed. On a fresh checkout, copy `.env.example` to `.env` and set `POSTGRES_PASSWORD` first.

```sh
make
```

Make starts the stack and prints the portal address (normally **http://127.0.0.1:3000**). Use `make status` to inspect services, `make logs` to follow logs and `make stop` to stop the stack while keeping your data.

Next.js sends same-origin requests under `/portal-api` to FastAPI. The API reads and writes local PostgreSQL. Submissions enter the existing worker pipeline. The isolated arbiter, reviewer version checks and customer-letter templates are shared with the investigation services.

## First administrator

The current development installation has an administrator named `admin`. Its generated password is stored locally in the ignored file `.env.portal-admin`. On a **fresh database**, run the following once from the repository root. The shell refuses to overwrite an existing credential file.

```sh
(umask 077; set -C; docker compose exec -T api python -m claimshield.portal.auth > .env.portal-admin)
```

Sign in by username or email. Passwords use salted scrypt hashes. Browser sessions use expiring HttpOnly cookies backed by server-side token digests. Changing a password or disabling an account revokes its current sessions. Compose binds the browser and API to loopback. Set PORTAL_HTTPS=1 when serving the portal through HTTPS. The older integration API uses its separate investigator bearer grants.

## Test the workflow

1. As **admin**, open **Accounts**, create an investigator and sign out.
2. As that **investigator**, use **Customers** to create a customer. New claims submitted by that customer inherit this investigator assignment.
3. As the **customer**, use **New claim** to enter the incident and policy number and upload photographs, a repair estimate or audio. Open the submitted claim to follow processing. A customer sees the customer-facing disposition, verified eligible compensation when applicable, outstanding document requests and a downloadable text letter.
4. In the **investigator** claim register, open the case. **Evidence** shows original files, extracted observations and policy clauses. Supplied damage boxes are drawn over the original image. A claim-local image referenced by a segmentation mask can be opened. The current extractor produces boxes and does not generate pixel masks. **Graph** displays relationships within the case. **Assistant** answers from validated evidence. **Review** requires supporting citations and justification. Reviews and supplementary evidence use decision version checks.
5. Use the investigator **Analytics** view to inspect assigned claims, open review priorities, processing time and measured usage. Use the administrator **Analytics** view for global totals and investigator assignment counts. Unknown cost appears as *Unknown*.
6. Under **Management**, select a claim to change its customer or investigator assignment. Account management also supports role changes, activation and password reset. **Evaluation** compares the recorded offline and provider-enabled synthetic runs. **Audit log** combines recent account administration and claim events.

## Development and verification

The portal implementation lives in `backend/claimshield/portal/` and `frontend/src/components/portal/`. Migration 0009 adds identities, assignments, sessions and account audit records. Browser login does not grant direct bearer access to the legacy APIs.

Run the backend suite against a disposable PostgreSQL database as described in the development plan. The portal regression creates all three roles, processes a claim, reviews and supplements it, checks assignment isolation and verifies session revocation. Run the frontend checks with:

```sh
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend test
```

The task navigation and visible claim statuses draw on the [GOV.UK task list](https://design-system.service.gov.uk/components/task-list/). The login and shared portal headers serve the [AXA vector logo](https://commons.wikimedia.org/wiki/File:AXA_Logo.svg) locally. Navigation and primary actions use AXA blue, with red accents on the login and dashboard. The portal uses the existing shadcn components and React Flow, with CSS transitions that respect reduced-motion preferences.

## Staff review and detailed analytics

Open **Review queue** from the investigator or administrator dashboard. Select a claim to inspect the original recommendation, its cited evidence and the decision version history. The advanced review form submits using the signed-in staff member's identity. Reassignment removes investigator access to the case and its versioned evidence.

In **Analytics**, select **Detailed analytics** for routing, agent outcomes, cost coverage and a claim-specific filter. The review queue, claim detail and analytics pages share staff navigation on desktop and mobile. Customer sessions cannot access these pages or their staff API responses.

This installation includes a synthetic demonstration claim and local accounts named demo_customer and demo_investigator. Their generated passwords are in the ignored .env.portal-demo file. The customer letter and investigator PDF report are separate downloads.

## Hackathon judge access

Run `make setup` from a fresh checkout with Python 3, Make and Docker Compose. Open **http://127.0.0.1:3001**, choose **Customer**, **Investigator** or **Administrator**, then select **Sign in**. The form prefills that demo account. The eye button reveals its generated password. The demo customer belongs to the demo investigator.

This local demo has its own PostgreSQL volume, API on port 8001 and generated credentials in the ignored, owner-readable `.env.judges`. All visitors to the demo login can access its administrator account. Use synthetic claims only. The standard `make start` installation keeps its separate accounts. Repeat `make setup` to rebuild, or run `make demo-stop` to stop while retaining data.

Customers can choose multiple files or use **Take a photo** on a camera-capable mobile browser. Desktop browsers may offer a file chooser. Selected photos receive local checks for exposure, resolution and detail before submission. A customer can remove and retake a photo or submit the original for review.
