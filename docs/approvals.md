# Exact task proposals and approval decisions

This API-only checkpoint persists an exact task proposal from a saved migration plan,
then records an explicit approve/reject decision. It **does not create a migration task**
or execute a tool. Explicit [internal task execution](migration-tasks.md) is a separate endpoint (#54).

Apply `python -m alembic upgrade head`. Use a saved plan from the
[migration-plan walkthrough](migration-plans.md). Create a session with its analysis ID,
or an unbound session; proposal creation binds an unbound session to the plan's analysis.
A session already bound to another analysis cannot use that plan.

```powershell
$url = "http://localhost:8000/api/projects/$projectId/sessions/$sessionId/approval"
$body = @{ plan_id = $planId; expected_revision = 0 } | ConvertTo-Json
$state = Invoke-RestMethod $url -Method Post -ContentType application/json -Body $body
$state.approval.payload | ConvertTo-Json -Depth 10
# Review the entire task payload. Choose approve or reject explicitly.
$decision = @{
    request_id = [guid]::NewGuid().ToString()
    decision = "approve"
    digest = $state.approval.digest
    expected_revision = $state.workflow.revision
} | ConvertTo-Json
$state = Invoke-RestMethod "$url/decision" -Method Post -ContentType application/json -Body $decision
Invoke-RestMethod $url
```

Use the current session workflow revision instead of zero if it has already advanced.
Proposal creation requires a running session with no execution plan and no unanswered
required clarification. One proposal is allowed per session. Repeating creation with
the same plan returns its current snapshot; another plan conflicts. To change the
proposal, create a new session. No payload editing endpoint exists.

The snapshot includes version 1, the sole operation `create_migration_task`, project,
session, plan, principal, and exact title/description/source IDs. SHA-256 covers canonical
UTF-8 JSON (sorted keys and compact separators). Decisions must echo this digest and
expected workflow revision. The server recomputes the stored payload digest and verifies
its bindings before accepting a decision. The API accepts neither replacement payloads
nor caller-selected principals. Proposal text, model instructions, ordinary messages,
and clarification answers cannot self-approve or invoke execution.

## Local identity boundary

The trusted dependency reads server environment `COPILOT_LOCAL_PRINCIPAL`, default
`local-operator`. IDs contain 1–100 ASCII letters, digits, underscore, dot, @ or hyphen;
invalid configuration fails 503. Request headers and JSON cannot select this identity.
Tests inject distinct trusted principals and verify denial across them. Changing the
server identity makes existing approvals inaccessible to the new identity.

This binding is **not authentication**: all callers of the same local server share its
operator identity. Do not expose the preview to untrusted users. Before multi-user
hosting, replace this dependency with authenticated identity and implement authorization
across projects/sessions and all other APIs. The existing local preview has no such
access-control layer. The principal value is an identifier, not a credential.

## Decisions, expiry and recovery

Creating a proposal enters `waiting_for_approval`. The server assigns a fixed 15-minute
expiry. Pending decisions at or after expiry are rejected with 409; that attempt persists
`expired` and ends the workflow as failed. GET is read-only and returns the stored status
and deadline: a pending record past its deadline is still unusable. No background expiry
worker or renewal is provided.

Approval records the decision UUID and timestamp, and keeps the workflow waiting for
future execution. Rejection records the decision and ends the workflow as failed.
Manual state transitions cannot turn an approval wait into running. Cancelling the
workflow prevents a new decision. Approving a task does not clear evidence gaps or
assert that the advisory migration plan is complete.

The session lock serializes competing decisions; one succeeds and others conflict.
An identical accepted decision UUID/digest/choice returns the current saved snapshot,
without another revision or timestamp. This acknowledgement remains valid after expiry;
it does not extend the approval or re-execute anything. Different decision IDs on a
finalized record, changed choices/digests, stale revisions and expired pending requests
return 409. Unknown decisions/extra fields return 422. Missing or wrong-project/principal
approvals return 404. POST bodies retain the session 16 KiB limit. Storage failures return
sanitized 503 and roll back the decision and workflow together. Reload and retry the same
UUID after a lost response; records survive restart.

## Storage

Migration `0011_approval_requests` adds `ApprovalRequest` / `approval_requests`, keyed
by session ID, with composite project/session and project/plan foreign keys. It stores
principal, immutable JSON payload, digest, status, creation/expiry/decision timestamps
and decision request UUID. Constraints enforce valid status and decision metadata.
The migration adds a project/ID unique key to migration plans for the composite FK.
Downgrade removes approvals while retaining sessions and plans. Back up before downgrade;
active approval waits need an explicit recovery plan.
