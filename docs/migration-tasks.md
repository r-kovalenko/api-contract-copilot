# Execute an approved internal migration task

Task creation is an explicit API call after the [approval decision](approvals.md).
It creates a task record inside this application's PostgreSQL database. It does not
create a GitHub issue, modify source code, run a command, or interpret the task text.

Apply `python -m alembic upgrade head`, create a proposal, review it, and approve it.
Then use the returned digest and workflow revision:

```powershell
$url = "http://localhost:8000/api/projects/$projectId/sessions/$sessionId"
$approval = Invoke-RestMethod "$url/approval"
$execute = @{
    digest = $approval.approval.digest
    expected_revision = $approval.workflow.revision
} | ConvertTo-Json
$result = Invoke-RestMethod "$url/migration-task" -Method Post -ContentType application/json -Body $execute
$result.task.payload.task
$result.workflow.status # completed
Invoke-RestMethod "$url/migration-task"
# A retry with the original body returns the same task ID and timestamp.
Invoke-RestMethod "$url/migration-task" -Method Post -ContentType application/json -Body $execute
```

The executor verifies the trusted local principal, approved decision, exact payload
hash/bindings, pending execution state and current revision. First execution must occur
before the proposal's existing 15-minute expiry. Approval does not extend that deadline.
Expired, rejected, missing, cancelled or altered approvals cannot create a task. The
caller cannot supply task data or choose an idempotency key. Only the immutable approved
payload is written. Local identity is still server configuration, not authentication;
keep this single-user preview local.

## At-most-once database effect

All decision, cancellation and execution operations lock the same session row. The
executor inserts the task, sets approval `consumed_at`, and checkpoints the workflow as
`completed` in one transaction. A unique approval-session constraint and unique server
idempotency key (the session UUID) enforce one task for that approval at the database
level. The approval remains `approved` and exposes its consumption timestamp.

Failures before commit roll back all three changes. A retry can safely attempt the
transaction again. If commit succeeds but the response is lost, a retry returns the
saved task, even with the original workflow revision or after the deadline. It does not
extend approval or write again. This behavior survives process restart. A changed digest
is rejected even on replay. A repeated approval decision remains an acknowledgement of
the saved decision and cannot create another task.

This guarantee applies to the internal transaction only. Future external issue creation
requires its own delivery/idempotency design; this endpoint does not call external APIs.

## Failure and read behavior

GET returns the task and current workflow for its project/session/principal, or 404 if
not found. POST uses the existing 16 KiB session body limit. Invalid/extra fields return 422;
wrong principal or missing approval returns 404; stale revisions, invalid state, expired
first execution, digest changes and inconsistent checkpoints return 409. Database failures
return sanitized 503. Reload approval/task state and retry the original body after an
uncertain result. Cancellation before execution prevents creation; completed workflows
cannot be cancelled or manually resumed through existing state transitions.

## Models and migration

Migration `0012_migration_tasks` adds `MigrationTask` / `migration_tasks`: UUID ID,
project/session, principal, unique idempotency UUID, exact proposal JSONB, digest and
creation timestamp. A composite FK binds the task to its project's approval. The
approval gains nullable `consumed_at`, constrained to approved status, and a composite
project/session unique key. Tasks block deletion of their referenced approval.

Downgrading deletes internal tasks and their consumption markers while preserving prior
approvals/workflows. Back up first; do not downgrade completed sessions and attempt to
replay their writes. Automated disposable-database checks verify schema round trips.
The browser task/approval cards remain a later UI checkpoint.
