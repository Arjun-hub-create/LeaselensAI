# Decisions, Assumptions, and Open Questions

## D-35: Login rate limiting

The login limiter is in memory, with limits of 5 failures per email and address pair, 20 per address, and 30 per email, every 15 minutes.

## D-36: Request size limits

Request bodies are capped at 1 MB, except uploads, which get the upload limit plus 1 MB of multipart overhead.

## D-37: Audit log

The audit log records state-changing API requests through a router dependency, writes each record in a separate session, and never stores request bodies or document text.
