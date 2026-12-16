# ClaimKit — Automated Business Claims Recovery

Freight brokers and transportation companies lose money because they fail to
recover charges for driver detention time, loading/unloading delays, additional
delivery expenses, missed appointments, and unexpected transportation costs.
Much of the supporting evidence is scattered across emails, receipts,
photographs, and documents.

ClaimKit collects evidence, identifies recoverable charges, assembles claim
packages, and tracks reimbursement — so a company can upload its shipment
documents and receive a report showing which expenses it may be entitled to
recover.

> **Two modes.** With no environment configured, ClaimKit runs the
> public **sample demo** (clearly labelled sample shipments, charges, and
> deadlines; no real data). Set `DATABASE_URL` + Supabase auth (below)
> and it runs **real-data mode**: PostgreSQL persistence, verified
> Supabase sign-in, per-organization data isolation, and evidence files
> in Cloudflare R2. Real customer data only ever lives behind sign-in;
> the public demo stays sample. No real credentials are in this repo.

## The problem, in dollars

| Recoverable charge | Example trigger |
| --- | --- |
| Driver detention time | Driver waits past free time at pickup / delivery |
| Loading / unloading delays | Dock delay beyond the scheduled window |
| Additional delivery expenses | Re-delivery, storage, lumper fees |
| Missed appointments | Appointment missed through no fault of the carrier |
| Unexpected transportation costs | Detours, tolls, or accessorials not in the original quote |

## Product

- **AI-powered document extraction** — pull dates, times, amounts, and
  parties from BOLs, PODs, invoices, emails, and photos.
- **Shipment and expense matching** — match each expense to the shipment,
  leg, and contract terms it belongs to.
- **Automated evidence collection** — gather the documents that support
  each charge into one packet.
- **Claim deadline tracking + reminders** — every claim carries a filing
  deadline; in-app reminders run 30/14/7/3/1 days before, due today, and
  overdue, with acknowledge/snooze. Reminders never send email.
- **Recovery analytics** — identified vs claimed vs recovered, recovery
  rate, average days to reimbursement (only where submitted/paid dates
  exist), charges by type, and recovery by carrier/counterparty, plus
  overdue/at-risk amounts. `GET /analytics/recovery`,
  `GET /deadlines/reminders`.
- **Claim packet generation** — assemble a reviewable packet per claim.
- **Email follow-up automation — with human approval** — follow-ups are
  drafted, never sent, until a human approves them. See
  `backend/automation/followups.py`. There is no code path that sends
  email without an explicit approval record.

## Tech stack

| Component | Technology |
| --- | --- |
| Frontend | Next.js + TypeScript |
| Interface | Tailwind CSS |
| Backend | Python + FastAPI |
| Database | PostgreSQL |
| Authentication | Supabase Auth |
| File storage | Cloudflare R2 |
| AI processing | LLM API + document extraction |
| Background jobs | Redis + Celery |
| Payments | Stripe |
| Hosting | Cloudflare + suitable application hosting |
| Version control / CI | GitHub Actions |

## Repository layout

```
claimkit/
├── frontend/          # Next.js + TypeScript + Tailwind
│   ├── app/           # App Router pages (incl. dashboard)
│   ├── components/    # Shipment cards, detention calculator, deadlines
│   ├── dashboard/
│   └── services/      # Typed API client for the FastAPI backend
├── backend/           # Python + FastAPI
│   ├── api/           # Routers: shipments, claims, deadlines
│   ├── models/        # SQLAlchemy / Pydantic models
│   ├── services/      # Claim calculation + packet assembly
│   ├── document_processing/  # Text extraction stub (LLM-ready)
│   └── automation/    # Follow-up drafts + human-approval gate
├── database/
│   ├── migrations/    # 0001_initial.sql, 0002_real_data.sql
│   └── schemas.sql    # shipments, charges, claims, evidence, deadlines
├── tests/
│   ├── frontend/
│   ├── backend/
│   └── integration/
├── docs/
│   ├── architecture.md
│   ├── roadmap.md
│   └── product-requirements.md
└── .github/workflows/ # CI
```

## Run locally

### Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
# API docs: http://localhost:8000/docs
# Health:    http://localhost:8000/health
```

Without `DATABASE_URL` the backend runs the in-memory sample demo.
Setting `DATABASE_URL` switches to real-data mode (see next section) —
auth is then required and the API fails closed if Supabase is not
configured.

### Frontend

```bash
cd frontend
npm install
npm run dev
# http://localhost:3000  (dashboard: http://localhost:3000/dashboard)
```

With no `NEXT_PUBLIC_*` vars set, the dashboard renders the labelled
sample demo. Real-data mode needs all three frontend vars below.

### Tests

```bash
# Backend (no extra deps beyond pytest)
cd backend && python -m pytest ../tests/backend -v
# Frontend smoke test
cd frontend && npm test
```

## Turn on real-data mode

Demo mode needs nothing. To run with real data behind sign-in:

1. **Create a Supabase project** (supabase.com). Note the project URL,
   anon key, and the Postgres connection string (Project Settings →
   Database). In Authentication, create your user (email + password).
2. **Apply the schema**: paste `database/migrations/0002_real_data.sql`,
   then `database/migrations/0003_reminders_analytics.sql`, then
   `database/migrations/0004_email_sending.sql`, into the
   Supabase SQL editor and run them (all idempotent), or apply each
   with `psql "$DATABASE_URL" -f <file>`.
3. **Create a Cloudflare R2 bucket** and an API token for it. Evidence
   uploads are refused in real-data mode until R2 is configured, so
   files are never silently lost. Evidence is never public: downloads
   go through `GET /evidence/{id}/download` with auth + org checks.
4. **Backend env vars** (Render → claimkit-api → Environment):
   `DATABASE_URL`, `SUPABASE_URL`, `CLAIMKIT_BOOTSTRAP_ADMIN_EMAILS`
   (your email — grants admin of your workspace on first sign-in),
   `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`,
   `R2_BUCKET`, and `CORS_ORIGINS` set to your frontend origin.
   Legacy HS256 Supabase projects may set `SUPABASE_JWT_SECRET`
   instead of relying on JWKS.
5. **Frontend env vars** (Vercel): `NEXT_PUBLIC_API_URL` (the Render
   backend URL), `NEXT_PUBLIC_SUPABASE_URL`,
   `NEXT_PUBLIC_SUPABASE_ANON_KEY`. Redeploy both.
6. **Verify**: `GET /health` on the backend shows `"mode": "real-data"`.
   Sign in at `/login`; your workspace starts empty (no sample rows).
   Add teammates by creating their Supabase users, then setting their
   `org_id` + `role` in the `users` table to match yours.

Keep a separate deployment (or no env vars) for the public sample
demo — never point the public demo at a real database.

**Email sending** (approved follow-ups only, real-data mode): set
`RESEND_API_KEY` + `CLAIMKIT_EMAIL_FROM` (verify your sending domain in
Resend first), or the SMTP fallback `SMTP_HOST`/`SMTP_PORT`/
`SMTP_USERNAME`/`SMTP_PASSWORD`/`SMTP_USE_TLS` + `CLAIMKIT_EMAIL_FROM`.
Resend wins when both are set. With neither configured, sending fails
closed (503) and the draft stays approved-not-sent. Demo mode never
sends real email — it records a labelled simulation.

Still stubs, honestly: Stripe billing is not
wired; background jobs (Redis/Celery) are not wired — extraction and
deadline checks run in-request / on demand.

## Roles — Admin / Staff / Viewer

| Role | Can do |
| --- | --- |
| Admin | Everything staff can do, plus admin-only actions: changing a claim filing deadline (`PATCH /claims/{id}/deadline`) |
| Staff | Create claims, generate packets, draft / approve / reject / send follow-ups (sending still needs an approval record), upload and extract documents |
| Viewer | Read-only: list shipments, claims, deadlines, drafts, evidence, library, and the audit log. Every write returns 403 |

Roles are defined in `backend/models/roles.py` and enforced in
`backend/services/auth.py` (`require_roles` / `check_role`). In
real-data mode the role comes from the verified Supabase JWT + the
`users` table; the `X-ClaimKit-Role` header grants nothing there. In
demo mode only, that header selects a role for the sample data — it is
**not**
production auth. Production design is in
`backend/services/supabase_auth.py`: Supabase Auth JWT (Bearer token),
verified against Supabase's JWKS, role looked up in the `users` table
(`database/schemas.sql`). Implement that before any pilot user touches
real data.

## Document storage — Cloudflare R2

Files are stored in Cloudflare R2 (S3-compatible) under
`shipments/<shipment_id>/<evidence_id>-<filename>`; only the storage
key, filename, content type, size, and SHA-256 are stored in the
database. See `backend/services/storage.py` — credentials come only
from `R2_*` environment variables, never from code. With no R2
configured the starter validates the upload and returns metadata with
`backend: "local-stub"`; it does not pretend a file is in R2. Upload
via `POST /documents/upload` (PDF / JPEG / PNG / WebP, max 25 MB) or
the dashboard Upload form. There are no sample PDFs or photos in the
repo — the labelled samples are `.txt` documents in
`backend/document_processing/samples/` (also `tests/fixtures/`).

## Searchable document library

`GET /library/search?q=&shipment_id=&kind=&min_amount=&max_amount=&date_from=&date_to=`
searches evidence by shipment, date, type, amount, and keyword. See
`backend/services/library.py` and `backend/api/library.py`.

## AI document classification (starter)

`backend/document_processing/classifier.py` labels documents BOL /
receipt / photo / invoice / email with a confidence score. With
`GEMINI_API_KEY` set it asks Google Gemini (model from `GEMINI_MODEL`,
default `gemini-3.8-flash`); without a key — or on any Gemini failure —
it falls back to filename + keyword heuristics. Results carry
`source: "gemini" | "rule-based"` so callers can tell which path ran.

## Expense matching & rules engine

- Matching (`backend/services/matching.py`): expense → shipment by
  exact reference, reference in text, carrier, or lane; low-confidence
  matches (< 0.7) need human review.
- Rules (`backend/services/rules.py`): flags detention, loading /
  unloading delay, additional delivery, missed appointment, and
  unexpected transport charges as potentially recoverable, with the
  evidence still needed per charge.

## Sample workflow

1. Open the dashboard — three sample shipments are listed with their
   recoverable charges and claim status.
2. Use the detention calculator: enter free time, arrival, and departure,
   and it computes billable detention hours and the amount at your rate.
3. Open a claim — see the matched evidence, the deadline, and the packet
   checklist.
4. Draft a follow-up — the draft is created in `status: draft`. It can
   only move to `approved` / `sent` through the explicit approval step in
   `backend/automation/followups.py`. Nothing is emailed from this starter.

## Roadmap

See `docs/roadmap.md` — including Days 61–75 (security and customer
testing: audit logs, role-based access, document-processing accuracy,
error handling, real-world sample workflows, pilot users) and Days 76–90
(commercial launch: Stripe billing, pricing plans, onboarding, product
documentation, marketing website, converting pilots to paying customers).

## Contributing / licence

MIT — see `LICENSE`. This is a starter scaffold: document extraction and
classification call Google Gemini when `GEMINI_API_KEY` is set and fall
back to a rule-based implementation otherwise, storage is local /
in-memory until Supabase + R2 are configured, and payments are not wired
up until Stripe is configured.
