# Workflow review workspace

Open a saved **Impact report**, then choose **Open migration workflow**. Start a review
session for that report or select an existing project session. A session tied to a different
analysis is rejected by the view; open its report or create a new session.

1. Save conversation notes. Notes are escaped plain text, not commands or approval.
2. Generate a migration plan. Review its ordered steps, source IDs, test checklist,
   open questions and evidence gaps. Offline plans always require human review.
3. Choose **Prepare task proposal**. The server freezes the exact plan's proposed task.
4. Review the displayed task, sources, principal, expiry and proposal identity. Check
   **I reviewed this exact task proposal** before choosing **Approve proposal**, or reject it.
5. Approval does not create a task automatically. Choose **Create approved internal task**
   explicitly. The saved task ID remains visible after reload.

The workspace displays loading, empty, error, pending, approved, rejected, expired and
consumed states. Expired proposals disable actions. Decisions echo the displayed digest
and workflow revision. Buttons and synchronous action locks prevent double submissions.
A server rejection or uncertain request blocks further actions until **Reload workflow**
refreshes saved state. Message/decision retries retain their request UUID while this
workspace remains mounted; network events never execute writes or approve actions.

## Live activity and safety

A session SSE subscription validates event kind, scope, cursor, resource IDs and typed
metadata before rendering a fixed activity label. Replayed IDs are ignored. Up to 50
notifications are retained in memory; bursts coalesce refreshes of the saved cards.
Sources/reports stay available in the impact report directly below the workspace.
Tool activity shows saved operation/status entries; no tool is invoked by displaying it.

Connections rotate/reconnect using the last accepted cursor. Native automatic reconnect
is replaced by a fresh EventSource so a stale `after` query cannot conflict with a newer
Last-Event-ID header. Terminal sessions close the stream. Malformed supported events
stop live updates with a visible error; unknown named event kinds are ignored and cannot
choose a component or action. **Reload workflow** reloads cards and starts a fresh stream.
Hiding the workspace, switching sessions/reports/projects or leaving the report closes
subscriptions, clears reconnect timers and aborts outstanding view requests.

All message, plan and proposal text is rendered through React text nodes. No HTML parser,
model-selected component, script execution or model-provided navigation URL is used.
Approval/task reads still use the trusted local server principal; this is not multi-user
authentication. The server remains authoritative for approval expiry, stale revisions,
principal/project binding and at-most-once task execution.

## Current limits

This step adds review UI, not automatic assistant responses, a live LLM, clarification
answer controls or tool-run initiation. Existing API walkthroughs cover those operations.
Conversation history has 100-message pages; tool history is bounded to 100 entries (the
current execution plan allows at most 10 attempts). Plan lookup uses the 100 most recent
project plans until a proposal exists; the proposal's exact plan is then fetched by ID.
Session history has 20-item pages. Full-page refresh reloads snapshots rather than storing
potentially sensitive conversation data in browser storage.

Use synthetic data in this local preview. No GitHub issue is created by the internal task
button. See [approvals](approvals.md), [task execution](migration-tasks.md), and
[event transport](events.md) for backend behavior and recovery semantics.

The browser walkthrough checks the new review session against the creation response before preparing a rejection. Both proposal and decision requests must belong to that second session, and the proposal must reference the original plan.
