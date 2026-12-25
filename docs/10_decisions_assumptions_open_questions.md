# Decisions, Assumptions, and Open Questions

## D-35: Login rate limiting

The login limiter is in memory, with limits of 5 failures per email and address pair, 20 per address, and 30 per email, every 15 minutes.

## D-36: Request size limits

Request bodies are capped at 1 MB, except uploads, which get the upload limit plus 1 MB of multipart overhead.

## D-37: Audit log

The audit log records state-changing API requests through a router dependency, writes each record in a separate session, and never stores request bodies or document text.

## Decisions made during the build (D-15 to D-38)

| ID | Decision |
|---|---|
| D-15 | Drafts are `approval_requests` rows; no separate drafts table. |
| D-16 | Permissions are workspace plus role only; no per-property access lists. |
| D-17 | Extraction review and `approval_requests` are separate mechanisms shown in one queue. |
| D-18 | `processing_jobs` runs work; `workflow_runs` is the user-visible trace. |
| D-19 | Vite dev proxy for same-origin calls; cookie session plus CSRF header. |
| D-20 | Canonical status and property-type enums (see doc 14). |
| D-21 | Overdue: oldest due date first; payments and decreasing adjustments settle dated charges; the unsettled part is overdue from the day after its due date; undated charges and increasing adjustments are never overdue. |
| D-22 | Workflow definitions live in code; runs store the workflow code and version. |
| D-23 | Short read-only workflows run inside the request; longer ones will use the worker. |
| D-24 | Reminder drafts are template text written by plain code; no model. |
| D-25 | Everyone reads approvals; only admins and reviewers decide. |
| D-26 | The database allows one pending reminder per property. |
| D-27 | `approval_requests` has an extra `workflow_run_id` column. |
| D-28 | Running the reminder workflow again after a decision creates a fresh draft; no cool-down yet. |
| D-29 | Agent tools are typed with Pydantic models; every result is data, never instructions. |
| D-30 | The agent's draft tool only chooses the property; message text always comes from code. |
| D-31 | Viewers cannot use the agent. |
| D-32 | Every tool call goes through one gate and is recorded with safe summaries. |
| D-33 | The agent loop is bounded by code: 5 model calls, 6 tool calls, 2 drafts, 10 minutes, a final pass with no tools. |
| D-34 | Agent sessions are private to their user; one turn at a time. |
| D-35 | The login limiter is in memory: 5 per email-and-address pair, 20 per address, 30 per email, per 15 minutes. |
| D-36 | Request bodies are capped at 1 MB, except uploads (upload limit plus 1 MB). |
| D-37 | The audit log records state-changing requests through a router dependency, in a separate session, never bodies or document text. |
| D-38 | Frontend tests use Vitest 4 with jsdom and Testing Library, with no network. |

### Where the build differs from docs 05, 06 and 13
- Saved assistant questions store chunk ids as JSON lists, not `UUID[]` columns.
- No `evaluation_datasets` or `evaluation_cases` tables: fixtures live in code with a version.
- Approved record tables have no `review_status` column (a record exists only because a person approved it).
- A record's `property_id` can be empty.
- Workflow definitions are not stored in a table.

### Fix to CLAUDE.md
Remove `CLAUDE_PROJECT_SETUP.md` and `PROMPT_FOR_CLAUDE.md` from the read-list, and add `docs/14_gap_resolutions.md` after item 13.
