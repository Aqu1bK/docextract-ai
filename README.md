# DocExtract AI

DocExtract AI is an AI-powered document extraction and human review platform: it turns messy business PDFs (invoices, RFPs, contracts, bills of lading) into structured, reviewed, exportable data.

![License](https://img.shields.io/badge/license-MIT-green.svg)
![Python](https://img.shields.io/badge/python-3.12-blue.svg)
![Node](https://img.shields.io/badge/node-20-yellow.svg)
![Status](https://img.shields.io/badge/status-Live%20Demo-green.svg)
![Phase](https://img.shields.io/badge/phase-11%20Complete-blue.svg)
[![CI](https://github.com/Aqu1bK/docextract-ai/actions/workflows/ci.yml/badge.svg?branch=development)](https://github.com/Aqu1bK/docextract-ai/actions/workflows/ci.yml)

> **Current status: Phase 12 — Testing, Docs, Interview Pack.**
> The application is live on free-tier infrastructure with Mock Mode extraction. Local Docker Mode with real Vision LLM extraction is available for technical demos. See [docs/phase-plan.md](docs/phase-plan.md) for the full roadmap.

## ⚡ 30-second version

**What:** Upload a messy PDF — invoices, RFPs, contracts, bills of lading — get structured fields back with a confidence score on every value. Low-confidence values go to a human reviewer; every decision lands in an append-only audit trail; approved data exports as JSON/CSV.

**Why it is different:** human-in-the-loop by design, not fully automated guessing — the reviewer sees the source PDF beside the extracted values, and the audit trail answers "who decided what, when" months later.

**See it now:** [Live demo](https://docextract-ai-one.vercel.app) → sign in as `admin@demo.docextract.ai` / `DemoAdmin123!` (public demo credentials, mock mode, synthetic data). Prefer your own machine? [Local setup guide](docs/LOCAL_SETUP.md).

**Demo video:** <!-- VIDEO_LINK -->

## Live Demo

**URL:** [https://docextract-ai-one.vercel.app](https://docextract-ai-one.vercel.app)

| Role | Email | Password |
| --- | --- | --- |
| Admin | admin@demo.docextract.ai | DemoAdmin123! |
| Reviewer | reviewer@demo.docextract.ai | DemoReviewer123! |
| Uploader | uploader@demo.docextract.ai | DemoUploader123! |
| Viewer | viewer@demo.docextract.ai | DemoViewer123! |

**Note:** The demo uses synthetic data and **Mock Mode** (no real AI calls) by default. Every page is labeled "Demo Mode". For real Vision LLM extraction, see [Local Docker Mode](#local-docker-mode-real-vision-llm) below.

## What is DocExtract AI?

Business documents arrive as PDFs, not as clean data. Someone has to open each invoice, contract, or bill of lading, read the fields, and retype them into a spreadsheet or an internal system. This manual work is slow, error-prone, and leaves no record of who entered or changed what.

DocExtract AI automates the first pass. A user uploads a PDF, a pipeline extracts structured fields and tables, detects the document type, and attaches a confidence score to every field. Fields the system is unsure about (confidence below a threshold) are flagged for a human, who sees the original PDF page next to the extracted values, corrects them if needed, and approves the result.

The output is trusted data: approved extractions can be exported as JSON or CSV, and every action — upload, edit, approval, export — is written to an audit trail. The public demo runs in Mock Mode (deterministic, pre-defined results, no AI calls); the same code can run in Local Docker Mode with a real Vision LLM (a language model that reads page images).

## Two Operating Modes

| | Public Online Demo | Local Docker Mode |
| --- | --- | --- |
| **AI provider** | MockExtractionProvider (Mock Mode) | Vision LLM (OpenAI or OpenAI-compatible) |
| **Cost** | $0 (free tiers) | Paid API usage, on your own key |
| **Where it runs** | Vercel + Render + Supabase | Docker Compose on your machine |
| **Use case** | Recruiters and hiring managers via a live link | Technical interviews and screen-share demos |

**Public Online Demo (Mock Mode).** The hosted deployment must be free, fast, always available, and safe. It therefore never calls an external AI provider. The `MockExtractionProvider` returns deterministic, pre-defined results so the demo behaves the same way on every visit. The UI is clearly labeled "Demo Mode". See [docs/demo-mode-explanation.md](docs/demo-mode-explanation.md).

**Local Docker Mode (Real Vision LLM).** The full real pipeline runs on your machine with Docker Compose: PDF pages are rendered to images, sent to a Vision LLM, and the response is validated with Pydantic before being stored. Your API key never leaves your machine. See [docs/local-docker-mode-explanation.md](docs/local-docker-mode-explanation.md).

Switching between providers is a configuration change (`EXTRACTION_MODE`), not a code change — this is the Extraction Provider abstraction.

## Features (MVP Complete)

The following features are defined in the [product contract](docs/product-contract.md) and delivered phase by phase:

### Core Features (Phases 1-9)
- ✅ Email/password login with four roles: Admin, Reviewer, Uploader, Viewer (RBAC — role-based access control)
- ✅ PDF upload with size (10 MB) and page (20) limits
- ✅ Asynchronous extraction pipeline backed by a PostgreSQL job queue
- ✅ Light Parser (pypdf) text extraction for native PDFs
- ✅ Document type detection: invoice, RFP, contract, bill of lading
- ✅ Structured field and table extraction
- ✅ Per-field confidence scores with low-confidence flagging
- ✅ Review screen: source PDF page beside extracted fields, edit / approve / reject
- ✅ Complete audit trail of every change
- ✅ Export of approved data as JSON or CSV
- ✅ "Demo Mode" labeling in the UI, exports, and audit log

### Advanced Features (Phases 10-11)
- ✅ Local Docker Mode with real Vision LLM extraction (OpenAI GPT-4o Vision)
- ✅ Multi-provider Vision LLM support (OpenAI, Groq, OpenRouter)
- ✅ Capability negotiation for structured outputs (ADR-005)
- ✅ Tolerant response models with quality gap logging (ADR-006)
- ✅ Public deployment on free-tier infrastructure (Vercel, Render, Supabase)
- ✅ Automated CI/CD with GitHub Actions
- ✅ Keep-alive system for Render free tier (cron job every 5 minutes)

## Architecture Overview

### System Context (C4 Level 1)

```mermaid
flowchart TB
    admin["Admin<br/>manages users and settings"]
    reviewer["Reviewer<br/>reviews and approves extractions"]
    uploader["Uploader<br/>uploads documents"]
    viewer["Viewer<br/>reads approved documents"]

    dxa["DocExtract AI<br/>document extraction and<br/>human review platform"]

    auth["Supabase Auth<br/>(login, hosted demo)"]
    storage["Object Storage<br/>Supabase Storage (hosted)<br/>MinIO (Local Docker Mode)"]
    db["PostgreSQL 16<br/>data, job queue, audit"]
    vlm["Vision LLM<br/>(OpenAI-compatible)<br/>Local Docker Mode only"]

    admin --> dxa
    reviewer --> dxa
    uploader --> dxa
    viewer --> dxa

    dxa --> auth
    dxa --> storage
    dxa --> db
    dxa -. "page images, real mode only" .-> vlm
```

ASCII fallback:

```text
 Admin  Reviewer  Uploader  Viewer
   |        |         |        |
   +--------+---------+--------+
                     |
          +---------------------+
          |    DocExtract AI    |
          | (extraction + human |
          |  review platform)   |
          +---------------------+
            |      |       |   (dashed = Local
            |      |       |    Docker Mode only)
   +--------+   +-------+  |   +----------------+
   | Supabase|  | Object|  +-->|   Vision LLM   |
   |  Auth   |  |Storage|      | (OpenAI-comp.) |
   +---------+  +-------+  +-> +----------------+
                       |    |
                 +-----------+
                 | PostgreSQL|
                 | 16 (data, |
                 | job queue)|
                 +-----------+
```

### Container Diagram (C4 Level 2)

```mermaid
flowchart TB
    user["User (browser)"]

    subgraph dxa["DocExtract AI"]
        web["Web App<br/>Next.js App Router, TypeScript,<br/>Tailwind CSS, shadcn/ui"]
        api["API<br/>FastAPI + Pydantic v2<br/>REST, /api/v1"]
        worker["Extraction Worker<br/>polls the PostgreSQL queue"]
        db[("PostgreSQL 16<br/>documents, fields,<br/>jobs, audit")]
        store[("Object Storage<br/>Supabase Storage / MinIO<br/>PDF files")]
    end

    provider["Extraction Provider<br/>MockExtractionProvider (default)<br/>or Vision LLM (OpenAI-compatible)"]

    user --> web
    web --> api
    api --> db
    api --> store
    worker --> db
    worker --> store
    worker --> provider
```

ASCII fallback:

```text
                        +------------------+
                        |   User (browser) |
                        +---------+--------+
                                  |
                        +---------v--------+
                        |  Web App         |
                        |  Next.js + TS    |
                        |  (Vercel)        |
                        +---------+--------+
                                  | HTTPS /api/v1
                        +---------v--------+
                        |  API             |
                        |  FastAPI         |
                        |  (Render)        |
                        +---+----------+---+
                            |          |
              +-------------+          +--------------+
              |                                       |
     +--------v--------+                   +----------v----------+
     | Object Storage  |                   | PostgreSQL 16       |
     | Supabase        |                   | data + job queue    |
     | Storage / MinIO |                   | + audit trail       |
     +--------^--------+                   +----------^----------+
              |                                       |
     +--------+---------------------------------------+--------+
     |            Extraction Worker                          |
     |            polls queue, runs pipeline                 |
     +--------------------------+----------------------------+
                                |
                  +-------------v--------------+
                  | Extraction Provider        |
                  | MockExtractionProvider     |
                  | (default) or Vision LLM    |
                  | (Local Docker Mode)        |
                  +----------------------------+
```

## Tech Stack

| Layer | Technology | Purpose |
| --- | --- | --- |
| Frontend | Next.js 15 (App Router), TypeScript (strict), Tailwind CSS, shadcn/ui | Reviewer UI, upload, demo badge |
| Frontend state/data | TanStack Query, React Hook Form + Zod | Server data fetching, form validation |
| PDF viewing | react-pdf (PDF.js) | Show source pages beside extracted fields |
| Backend | Python 3.12, FastAPI, Pydantic v2 | REST API, request/response validation |
| Database access | SQLAlchemy 2.x, Alembic | Models and migrations |
| PDF parsing | pypdf (Light Parser) | Text extraction from native PDFs |
| Page rendering (local only) | pdf2image + Poppler | Render PDF pages to images for the Vision LLM |
| AI (local only) | OpenAI Python SDK | Vision LLM extraction calls |
| Database | PostgreSQL 16 | Data, job queue, audit trail |
| Hosted infra | Supabase (Postgres + Auth + Storage), Vercel, Render | $0 public demo |
| Local infra | Docker Compose, MinIO | Local Docker Mode with real extraction |
| CI/CD | GitHub Actions | Automated testing and deployment |

## Getting Started

**Prerequisites:** Git, Python 3.12, Node 20, Docker (with Compose) for Local Docker Mode.

### Quick Start (Public Demo)

Visit [https://docextract-ai-one.vercel.app](https://docextract-ai-one.vercel.app) and log in with any of the demo credentials above. No setup required.

### Local Development

```bash
# 1. Clone
git clone https://github.com/Aqu1bK/docextract-ai.git
cd docextract-ai

# 2. Install dependencies
cd apps/api
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

cd ../web
npm install

# 3. Set up environment
cd ..
cp .env.example .env
# Edit .env with your Supabase credentials (see .env.example for details)

# 4. Run database migrations
cd apps/api
alembic upgrade head

# 5. Start the API
uvicorn app.main:app --reload --port 8000

# 6. Start the frontend (in a new terminal)
cd apps/web
npm run dev

# 7. Open http://localhost:3000
```

### Local Docker Mode (Real Vision LLM)

For real AI extraction on your machine:

```bash
# 1. Clone the repository
git clone https://github.com/Aqu1bK/docextract-ai.git
cd docextract-ai

# 2. Configure environment
cp .env.example .env

# 3. Edit .env:
#    - Set EXTRACTION_MODE=vision
#    - Add your OPENAI_API_KEY
#    - Configure Supabase credentials

# 4. Start the full stack
docker compose -f docker/docker-compose.yml up --build

# 5. Open http://localhost:3000
```

Your API key never leaves your machine. See [docs/local-docker-mode-explanation.md](docs/local-docker-mode-explanation.md) for details.

Key environment variables (full list in [.env.example](.env.example)): `EXTRACTION_MODE` (`mock`, `vision`, or `light_parser`), `CONFIDENCE_THRESHOLD`, `MAX_UPLOAD_MB`, `MAX_PAGES`, `RETENTION_DAYS`, `MAX_VISION_PAGES`.

## Project Structure

```text
docextract-ai/
├── .github/
│   ├── CONTRIBUTING.md             # how to contribute
│   ├── PULL_REQUEST_TEMPLATE.md    # PR checklist
│   └── workflows/                  # CI/CD workflows
│       └── deploy.yml              # Automated testing and deployment
├── apps/
│   ├── api/                        # FastAPI backend
│   │   ├── app/                    # Application code
│   │   ├── tests/                  # Test suite (150+ tests)
│   │   └── alembic/                # Database migrations
│   └── web/                        # Next.js frontend
│       ├── app/                    # App Router pages
│       ├── components/             # React components
│       └── lib/                    # API client, utilities
├── docker/                         # Docker Compose setup
│   ├── docker-compose.yml          # Full stack orchestration
│   ├── Dockerfile.api              # Backend image
│   ├── Dockerfile.web              # Frontend image
│   └── Dockerfile.worker           # Worker image
├── docs/
│   ├── adr/                        # Architecture Decision Records
│   │   ├── ADR-001-public-demo-uses-mock-mode.md
│   │   ├── ADR-002-local-docker-uses-real-vision-llm.md
│   │   ├── ADR-003-use-pypdf-instead-of-pymupdf.md
│   │   ├── ADR-004-postgres-queue-instead-of-redis.md
│   │   ├── ADR-005-openai-compatible-provider-negotiation.md
│   │   └── ADR-006-vision-output-quality-and-observability.md
│   ├── architecture.md             # System architecture (arc42)
│   ├── demo-mode-explanation.md    # Mock Mode documentation
│   ├── local-docker-mode-explanation.md  # Vision LLM setup
│   ├── phase-plan.md               # 12-phase delivery roadmap
│   └── product-contract.md         # Requirements and scope
├── scripts/
│   ├── init_project.ps1            # Windows structure initializer
│   └── init_project.sh             # Unix structure initializer
├── .env.example                    # Environment template
├── .gitignore
├── LICENSE
├── Makefile                        # Common commands
└── README.md
```

## Testing & CI

Three layers, run locally and in CI (`.github/workflows/ci.yml` — four parallel gates plus a web-quality gate and the E2E job):

| Layer | What it proves | Command |
| --- | --- | --- |
| Unit / component (336 pytest + 117 vitest) | Pipeline logic, queue claiming, RBAC scoping, UI composition — fast, exhaustive | `make test` |
| Coverage ratchet | Coverage never drops below the committed floor (backend ≥90%, frontend thresholds in `apps/web/vitest.config.ts`). Floors only move **up** by a deliberate commit — the policy is in [CONTRIBUTING.md](.github/CONTRIBUTING.md) | `pytest --cov-fail-under=90` · `npm run test:coverage` |
| End-to-end (Playwright, 14 tests) | The recruiter flow on the real Docker stack in mock mode: landing → login → upload → fields appear live (no reload) → correct a field → provenance + audit → export; plus viewer-scope walls | `make e2e` |

CI runs the backend suite against a real `postgres:16` service container and the E2E flow against the full Docker Compose stack; failed runs upload traces, videos, and coverage reports as artifacts. No `continue-on-error` anywhere — a gate that can be driven through is not a gate.

## Documentation

| Document | What it covers |
| --- | --- |
| [Product Contract](docs/product-contract.md) | Requirements, scope, success criteria |
| [Architecture](docs/architecture.md) | arc42-based architecture documentation |
| [API Reference](docs/api.md) | Every endpoint, gate, error code, pagination + upload contracts |
| [Security](docs/security.md) | AuthN/AuthZ model, secrets hygiene, audit trail, residual risks |
| [Deployment](docs/deployment.md) | Topology, env matrix, migrations, rollback, post-deploy checks |
| [Runbook](docs/runbook.md) | SRE playbooks: Signal → Diagnose → Fix → Verify |
| [Local Setup](docs/LOCAL_SETUP.md) | Step-by-step Local Docker Mode guide |
| [Interview Script](docs/interview-screen-share-script.md) | 2-minute demo beat sheet + CTO deep-dive outline |
| [Demo Mode](docs/demo-mode-explanation.md) | How and why Mock Mode works |
| [Local Docker Mode](docs/local-docker-mode-explanation.md) | The real Vision LLM setup |

Architecture Decision Records:

- [ADR-001 — Public Demo Uses Mock Mode](docs/adr/ADR-001-public-demo-uses-mock-mode.md)
- [ADR-002 — Local Docker Uses Real Vision LLM](docs/adr/ADR-002-local-docker-uses-real-vision-llm.md)
- [ADR-003 — Use pypdf Instead of PyMuPDF](docs/adr/ADR-003-use-pypdf-instead-of-pymupdf.md)
- [ADR-004 — Use Postgres Queue Instead of Redis](docs/adr/ADR-004-postgres-queue-instead-of-redis.md)
- [ADR-005 — OpenAI-Compatible Provider Negotiation](docs/adr/ADR-005-openai-compatible-provider-negotiation.md)
- [ADR-006 — Vision Output Quality and Observability](docs/adr/ADR-006-vision-output-quality-and-observability.md)

- [Phase Plan](docs/phase-plan.md) — all 12 delivery phases

## Deployment Status

### Production Deployment (Mock Mode)

| Component | Platform | Status |
|-----------|----------|--------|
| Frontend | Vercel | ✅ Live at [docextract-ai-one.vercel.app](https://docextract-ai-one.vercel.app) |
| API | Render | ✅ Live (free tier with keep-alive) |
| Database | Supabase | ✅ PostgreSQL 16 |
| Storage | Supabase | ✅ Object storage |
| Auth | Supabase | ✅ Email/password + demo users |

### Local Docker Mode (Real Vision LLM)

Requires `docker compose up --build` on your machine with an OpenAI API key. See [Local Docker Mode](#local-docker-mode-real-vision-llm) above.

## Limitations

We state these plainly:

- **The public demo does not run real AI.** It uses Mock Mode with deterministic, pre-defined results. Real Vision LLM extraction exists only in Local Docker Mode.
- **Free-tier hosting has limits.** Supabase pauses free projects after about 7 days of low activity; Render spins down free web services after 15 minutes without traffic (first request is then slow). A GitHub Actions cron job pings the API every 5 minutes to keep it warm. No availability SLA (service level agreement) is provided.
- **Single reviewer at a time.** No real-time collaborative editing.
- **No OCR (optical character recognition) on the hosted demo.** Scanned PDFs are only processed with the Vision LLM in Local Docker Mode.
- **Upload limits:** 10 MB and 20 pages per document; demo documents are deleted after 7 days.
- **Demo credentials are public** and shared by all visitors; the demo data is synthetic.
- **English-language documents only** in the MVP.

## Roadmap

Delivery is split into 12 phases — details and status in [docs/phase-plan.md](docs/phase-plan.md):

- ✅ **Phase 1:** Product Contract and Architecture Foundation
- ✅ **Phase 2:** Backend Skeleton
- ✅ **Phase 3:** Database Schema and Migrations
- ✅ **Phase 4:** Authentication and RBAC
- ✅ **Phase 5:** Storage and Upload Flow
- ✅ **Phase 6:** Extraction Engine
- ✅ **Phase 7:** Queue and Worker
- ✅ **Phase 8:** Review, Audit, Export
- ✅ **Phase 9:** Frontend Core
- ✅ **Phase 10:** Local Docker Real Vision Setup
- ✅ **Phase 11:** Public Online Deployment
- ⏳ **Phase 12:** Testing and Documentation (in progress)

## License

This project is licensed under the [MIT License](LICENSE).

## Acknowledgments

Built on established open-source projects — FastAPI, Next.js, pypdf, Poppler, PostgreSQL, and MinIO — and documented with the arc42 template and the ADR (Architecture Decision Record) practice popularized by Michael Nygard.

## Contact

For questions or feedback, open an issue on [GitHub](https://github.com/Aqu1bK/docextract-ai/issues).

## 🚀 Local Development Setup

Want to run DocExtract AI locally with real Vision LLM extraction?

**Quick links:**
- 📖 [Complete Setup Guide](docs/LOCAL_SETUP.md) — Step-by-step instructions, troubleshooting, and workflow
- 🌐 [Live Demo](https://docextract-ai-one.vercel.app) — Try instantly (mock mode)
- 🐳 [Docker Mode Docs](docs/local-docker-mode-explanation.md) — Architecture details

**Prerequisites:**
- Docker Desktop 24.0+ with Compose v2
- Git 2.40+
- Python 3.12+
- Supabase account (free tier)
- *(Optional)* OpenAI or Groq API key for Vision mode

**Quick start:**

```bash
# 1. Clone the repository
git clone https://github.com/Aqu1bK/docextract-ai.git
cd docextract-ai

# 2. Create a Supabase project and copy credentials
cp .env.example docker/.env
# Edit docker/.env with SUPABASE_URL, SUPABASE_ANON_KEY,
# SUPABASE_SERVICE_ROLE_KEY, and SUPABASE_JWT_SECRET

# 3. Create demo auth users in Supabase
export SUPABASE_URL="https://your-project.supabase.co"
export SUPABASE_SERVICE_ROLE_KEY="your-service-role-key"
python scripts/create_auth_users.py

# 4. Start the stack
docker compose -f docker/docker-compose.yml up --build -d

# 5. Seed demo data
docker compose -f docker/docker-compose.yml exec api python -m app.db.seed --demo

# 6. Open http://localhost:3000 and sign in with:
#    admin@demo.docextract.ai / DemoAdmin123!
```

**Need help?** See the [complete setup guide](docs/LOCAL_SETUP.md) for detailed instructions, troubleshooting, and development workflow.
