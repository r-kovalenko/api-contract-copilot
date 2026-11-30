# Clarification and follow-up checkpoint

This API-only step stores a lightweight three-step plan for a broad migration request
in an existing session. It asks only for missing **consumer_scope** and
**success_criteria**. Optional notes never cause a wait. Scope is descriptive context,
not a filesystem path, tool repository registration, or proof of impact.

Create a session using the [session walkthrough](sessions.md), then:

```powershell
$url = "http://localhost:8000/api/projects/$projectId/sessions/$sessionId/clarification"
$start = @{ request = "Plan our customer API migration"; expected_revision = 0 } | ConvertTo-Json
$state = Invoke-RestMethod $url -Method Post -ContentType application/json -Body $start
$state.questions
$answer = @{
    request_id = [guid]::NewGuid().ToString()
    expected_revision = $state.workflow.revision
    context = @{ consumer_scope = "Python customer client" }
} | ConvertTo-Json
$state = Invoke-RestMethod "$url/answers" -Method Post -ContentType application/json -Body $answer
$state.questions
# Save this request UUID and payload for retries; use a new UUID for a new answer.
$answer = @{
    request_id = [guid]::NewGuid().ToString()
    expected_revision = $state.workflow.revision
    context = @{ success_criteria = "Preserve customer lookup and pass compatibility tests" }
} | ConvertTo-Json
$state = Invoke-RestMethod "$url/answers" -Method Post -ContentType application/json -Body $answer
$state.workflow.status # running, same session
Invoke-RestMethod $url
```

Start may include a `context` object containing either or both required fields and
optional `notes`. Complete context stays running. Otherwise the workflow persists
`waiting_for_user`. Each accepted partial answer merges into saved context; omitted
or null fields preserve existing values. Nonblank new values replace the corresponding
field. After required answers exist, the same session returns to running. Follow-up
notes or corrections use the answers endpoint while execution has not started.

The stored request and lightweight plan are immutable. An identical start returns the
current state; a changed start conflicts. Answers use a request UUID and expected
workflow revision. Identical accepted retries return the **current** snapshot without
another message or revision, including after restart. Reusing a UUID for different
content, or for an ordinary message, conflicts. Concurrent new answers at one revision
serialize: one succeeds and the stale one receives409. Reload and explicitly resubmit.

Answers, message history, receipts and workflow revision commit atomically. Required
questions cannot be bypassed with manual workflow transitions or execution startup.
A manual transition to failed can cancel a waiting session. Approval waits and terminal
states cannot be resumed by answers. Once tool execution starts, new answers are rejected
to avoid changing its context in flight; create a new session for a new plan.

This checkpoint stores answers as user data. It does not authorize writes, run tools,
call a model, regenerate a migration proposal or claim that human answers resolve
source-evidence gaps. The existing explicit execution API can be used after clarification;
no background execution starts automatically. Ordinary session messages are conversation
history and do not answer the structured required fields. No browser UI is added here.

Inputs are bounded: request2000 characters, each context field1000 characters, serialized
answer4000 characters, POST body16KiB, session history1000 messages. Blank/unknown fields
return422, missing/cross-project sessions404, state/revision conflicts409. Storage errors
return generic503; retry the same request UUID after reloading. All endpoints are local,
single-user preview APIs without authentication.

Migration `0010_clarifications` adds one `Clarification` row per session with a composite
project/session foreign key, immutable request/plan JSON, merged context JSON and accepted
request receipts. GET reloads persisted state after restart. Downgrade deletes these
checkpoints while preserving session history and workflow state; do not downgrade active
waiting sessions without a recovery plan.
