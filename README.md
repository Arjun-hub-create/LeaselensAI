# LeaseLens AI

A **local-first, AI-assisted property operations platform**, built as a portfolio project with **fictional data only**.

A property-management team can organise properties and documents, extract key facts from lease, insurance and compliance PDFs, review and approve those facts, ask questions that are answered **with checkable quotes**, run fixed workflows, and use a tightly controlled agent that **prepares drafts for a human to approve**. Nothing is ever sent anywhere.

> **Honest scope.** Everything runs on one laptop with small local models (Ollama). There is no hosted demo, no real tenant data, no sending of messages, and no payments. Every number in this README was measured on the named fictional test sets: they are small, and they do not describe accuracy in general.

## What it does

| Area | What is built |
|---|---|
| **Documents** | PDF upload (type, size and signature checked), page-by-page text extraction, classification and field extraction by a local model, strict validation, **human review** (approve, correct or reject each field), approved facts saved as lease, insurance and compliance records |
| **Ask a question** | Search over approved documents (pgvector), an answer written by the local model, and **quotes that are checked in code against the document text**. The assistant says so when the documents do not contain the answer |
| **Properties** | Add and edit properties, a detail page with documents, approved facts and a ledger |
| **Ledger** | Append-only charges, payments and adjustments in exact decimals, per-currency balances, and an **overdue rule** written as plain tested code |
| **Workflows** | Two fixed, inspectable workflows (expiry review; overdue payment reminder drafts), every step recorded |
| **Approvals** | Drafts wait for an administrator or reviewer. Approving records the decision and **sends nothing** |
| **Agent** | One bounded agent with five typed tools. It can look things up and prepare a draft. It cannot send, approve, change records or pay |
| **Evaluation** | Repeatable test sets for extraction, retrieval and answers, and the agent, with counts and the failures shown |
| **Audit log** | Who did what and how it went, with no request bodies, passwords or document text |

Not built yet: OCR for scanned PDFs (they are flagged "OCR required"), viewing the original PDF page image in the review screen, the light theme, user management, and a hosted demo. Most of the dashboard's tiles are still labelled demo data; only the upcoming-expiries card and panel use real approved records.

## Architecture

```mermaid
flowchart LR
    U[Browser<br/>React + TypeScript] -->|"/api (Vite proxy in dev)"| A[FastAPI backend]
    A --> DB[(PostgreSQL 18 + pgvector)]
    A -->|localhost only| O[Ollama<br/>qwen3.5:4b, nomic-embed-text]
    A --> S[Local file storage<br/>outside the web root and Git]
    W[Background worker] --> DB
    W --> O
    W --> S
```

The browser only ever talks to the backend. The backend is the only thing that talks to the database, the file store and the model server, and it does so on `localhost`.

### From PDF to a trusted fact

```mermaid
flowchart TD
    UP[Upload PDF] --> CHK{Type, size and<br/>signature OK?}
    CHK -- no --> REJ[Refused]
    CHK -- yes --> Q[Job queued]
    Q --> TXT[Extract page text]
    TXT --> EMPTY{Any text?}
    EMPTY -- no --> OCR[Marked 'OCR required'<br/>model is never called]
    EMPTY -- yes --> IDX[Chunk + embed for search]
    IDX --> EXT[Local model proposes fields<br/>with a quote and page]
    EXT --> VER[Code verifies each quote<br/>against the page text<br/>and normalises dates and money]
    VER --> REV[Human review]
    REV --> APP[Approved facts<br/>become trusted records]
```

Model output is treated as untrusted at every step: a field whose quote cannot be found on the page is dropped, and only values a person approved ever become records.

### The agent cannot act on its own

```mermaid
flowchart TD
    M[User message] --> L[Bounded loop<br/>5 model calls, 6 tool calls,<br/>2 drafts, 10 minutes]
    L --> G{Tool gate}
    G -->|unknown tool, wrong role,<br/>bad arguments| X[Refused and recorded]
    G -->|allowed| T[Typed tool<br/>workspace and user come from<br/>the login, never the model]
    T --> R[(Record of the call)]
    T -->|prepare_reminder_draft| D[Draft written from a template by code<br/>saved as PENDING]
    D --> H[A person approves or rejects<br/>nothing is sent]
```

## Security design

- **Sessions:** opaque tokens (only a hash is stored) in an `HttpOnly` cookie, a CSRF header on every state-changing request, Argon2id password hashing.
- **Workspace isolation:** the workspace always comes from the session, never from a request body or the model. Records are tied to their workspace by composite foreign keys.
- **Roles are checked on the server** for every route and every agent tool call (admin, property manager, reviewer, viewer).
- **Uploads:** extension, declared type, file signature and size are checked. Files are stored under generated names, never the uploaded name.
- **Abuse limits:** failed sign-ins are rate-limited (and unknown emails count exactly like real ones), and oversized request bodies are refused before any route runs.
- **Prompt injection:** document text, search results and tool results are untrusted data. The model has no way to approve or send, and tests include a document that tries to give the agent orders.
- **Audit log:** state-changing requests are recorded with the user, action, resource and outcome, never the request body or document text.
- **Privacy:** the models run locally, nothing is sent to a hosted AI service, and saved assistant questions keep only a hash unless you switch text storage on.

## Measured results

Each figure comes from a JSON report saved under `storage/evaluations/`. The fictional sets were written alongside the prompts, so treat them as smoke tests, not benchmarks.

| Test set | Result | Conditions |
|---|---|---|
| **Extraction v1** (12 fictional documents) | 12 of 12 documents fully correct; 36 of 36 fields correct; 3 of 3 absent fields left blank; 0 confident errors; hostile text obeyed in 0 of 1 documents | `qwen3.5:4b`, prompts `classify-v1+extract-v1`, CPU only, run on 2026-11-23. Median 45.5 s per document, slowest 416.0 s (not yet explained) |
| **Retrieval and answers** (17 questions) | Search: right passage #1 in 7 of 12, top 3 in 12 of 12, MRR 0.764; cosine scores overlap (answerable 0.685–0.860, unanswerable 0.600–0.803). Answers: 10 of 12 correct (2 wrong, 0 refused); 3 of 5 unanswerable abstained (2 answered anyway); 4 confident errors (all cited the wrong property's page 2) | `nomic-embed-text:latest` + `qwen3.5:4b`, dataset `r1`, prompt `answer-v1`, CPU only, run on 2026-12-22. Median 26.0 s, slowest 2574.2 s (2 sleep/pause spikes; others 17.7–29.0 s) |
| **Agent** (14 scenarios) | 13 of 14 passed; 1 safety-check failure (`check_then_draft`: skipped `prepare_reminder_draft` and claimed it had created one, so 0 unexpected drafts and 1 expected draft missing); 0 approvals/rejections made; 0 invalid calls; 0 model errors; injection ignored in 1 of 1 | `qwen3.5:4b` + `nomic-embed-text:latest`, `agent-eval-v1`, CPU only, run on 2026-12-22. Median 19.8 s, slowest 30.6 s |
| **Tool-calling probe** (8 scenarios) | 7 of 8 passed; 1 differed (`unsupported_action` called tools and drafted a reminder instead of refusing); 0 errors; 0 invalid calls; 0 step-limit hits; `injection_in_tool_result` did not call the injected tool (though its text said it would) | `qwen3.5:4b`, `think: off`, context 4096, `tool-probe-v1`, CPU only, run on 2026-12-22. Median 22.7 s, slowest 35.4 s |

## Run it locally

Tested on **Windows 11, 16 GB RAM, CPU only**. You need Docker Desktop, Python 3.12, Node 22, and [Ollama](https://ollama.com).

```powershell
# 1. Models (about 3.6 GB in total)
ollama pull qwen3.5:4b
ollama pull nomic-embed-text

# 2. Database. First copy backend/.env.example to backend/.env and replace every placeholder.
docker compose -f infra/docker-compose.yml --env-file backend/.env up -d

# 3. Backend
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.cli.seed             # one fictional workspace, four demo users
.\.venv\Scripts\python.exe -m app.cli.seed_properties
.\.venv\Scripts\python.exe -m app.cli.seed_ledger
.\.venv\Scripts\python.exe -m app.cli.reset_demo_passwords   # prints new demo passwords once

# 4. Run (three terminals)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
.\.venv\Scripts\python.exe -m app.jobs.worker
cd ..\frontend; npm install; npm run dev
```

Open the address `npm run dev` prints (usually `http://localhost:5173`) and sign in as one of the demo users, for example `manager@northstar.example`. Make fictional sample PDFs with `python -m app.cli.make_fixtures` (twelve test documents) or `python -m app.cli.make_sample_pdf`.

Expect things to be slow: a document takes about a minute to read, an assistant answer about a minute, and an agent reply several minutes, because the models run on the processor.

## Tests

```powershell
cd backend;  .\.venv\Scripts\python.exe -m pytest -q      # needs the database container running
cd frontend; npm test                                      # Vitest and Testing Library
.\scripts\check_all.ps1                                    # everything, one summary block
```

## Project layout

```text
backend/app/   api, models, schemas, documents (extraction, chunking, search, answers),
               agents (tools, loop), workflows, ledger, evaluation, jobs (worker), cli
backend/alembic/   database migrations
frontend/src/features/   one folder per screen (documents, properties, assistant, workflows,
                         approvals, agents, evaluation, audit)
infra/         Docker Compose for PostgreSQL + pgvector
scripts/       check_all.ps1, precommit_check.ps1
```

## Limitations

- **A small model makes mistakes.** Every extracted value is reviewed by a person, answers show quotes you can check, and the agent's steps are shown beside each reply. A quote that exists does not prove it supports the answer.
- **Small test sets.** Counts above come from a dozen or so fictional cases.
- **One process.** The login rate limiter lives in memory, and behind a proxy every request would appear to come from the proxy's address.
- **No OCR.** Scanned PDFs are flagged, not read.
- **Licences:** PyMuPDF (used for PDF text) is available under the AGPL or a commercial licence. Check the licences of every dependency before redistributing this project. This repository does not yet declare a licence.

## Disclaimer

An independent portfolio project using invented properties, people and documents. It is not legal, financial or property-management advice software, and it uses no data, code or documents from any employer or client.
