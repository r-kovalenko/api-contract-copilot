# Three-repository demo and release checklist

## Start from an empty directory

Use a trusted Windows x64 or Linux x64 workstation with Python 3.12 (including
venv and pip), Git, ripgrep and a running local Docker Engine in Linux container
mode. Use a clean shell without cloud credentials. Allow downloads from GitHub,
PyPI and Docker Hub. No production data, API key, .env file or AWS account is needed.

```sh
mkdir copilot-review
cd copilot-review
git clone https://github.com/r-kovalenko/api-contract-copilot.git
cd api-contract-copilot
git rev-parse HEAD
python scripts/rehearse_demo.py --check
python scripts/rehearse_demo.py
```

The optional `--check` checks the Python minimum (3.12), platform support in the pinned oasdiff installer, Git, ripgrep and a running Linux Docker daemon
without installing packages or launching containers. The rehearsal repeats these
checks automatically. Clear any DOCKER_HOST override and select a local Unix
socket or Windows named pipe context. Check Python and network access separately.

For a release candidate, check out the reviewed commit before recording HEAD.
Use python3.12 if that is the interpreter name on Linux. The script creates three
temporary virtual environments, installs the locked dependencies, installs the
checksum-verified oasdiff binary under backend/.tools and fetches the
[reviewed demo commits](demo-mcp-clients.md). It runs both trusted demo servers
over stdio. The API runs in the test process. Docker publishes PostgreSQL with
pgvector on a random loopback port. Each run generates a fresh database password
and passes it through the environment. An unexpected or ambiguous port mapping
stops the run before tests connect. No existing
database URL is used.

After the MCP smoke check, look for `Evaluation passed` before pytest starts.
The rehearsal runs the same offline retrieval and contract comparison evaluation
as CI on its empty disposable database. It removes the evaluation schema before
the demo tests. A failed evaluation stops the rehearsal and triggers container
cleanup. The temporary report is discarded on exit. Use the CI evaluation
artifact for a lasting record.

## Draft release notes

Draft main-repository release notes locally with `python backend/release_notes.py PREVIOUS_SHA CANDIDATE_SHA`. Use full commit IDs from a trusted checkout with complete history. Review the first-parent subjects and full comparison, add user-facing changes and complete the checklist before publication. Split ranges longer than 500 entries.

## What to verify

1. Look for six successful MCP operations covering provider contracts and changes
   and consumer search, file reads and dependencies.
2. Expect **four passed** in pytest. The healthy case seeds both provider versions,
   compares them, gathers cited evidence and takes a migration through review.
   Restart and approval replay must create exactly one internal task. A rejected
   action creates none.
3. The other cases simulate one or both servers failing. The partial report
   must retain available evidence and a gap for each failed server. See the
   [assertions](evaluation.md#offline-demo-regression).
4. For an interactive UI review, follow the [local setup](../README.md) and
   [browser walkthrough](mvp-steps.md) separately. The automated rehearsal removes
   its database and temporary checkouts on normal exit and test failure. It leaves
   no browser session or saved workspace.

A download, checksum, Docker readiness, smoke or assertion failure stops the run.
Check the failing step, Docker context and network access before retrying.
After a forced interruption inspect Docker for a leftover demo container before
removing only that identified container. Never substitute a shared database.
Use synthetic inputs only. The local preview lacks authentication and the fake
model cannot establish live answer quality or latency.

## Save revision evidence

From a clean checkout, run `python scripts/rehearse_demo.py --record ../review.json`
to save a successful rehearsal. Choose a new path outside the checkout. The
command checks the main revision before and after the run, verifies both demo
checkouts against their pins and refuses dirty checkouts or existing output files.
The JSON records the three commits and completed checks. It contains no logs or
database settings. This local record still requires review against CI evidence.

## Save the workflow receipt

Download `demo-receipt-<run ID>-<attempt>` within seven days of a successful
Demo rehearsal. Compare all three commits in `demo-receipt.json` with the
candidate before linking the run in the release handover. A pull request run
can record a temporary merge commit. Dispatch again on the intended main
revision for release evidence. The receipt does not establish staging health.

## Release review

In the CI browser walkthrough, the reviewer approves one internal task and
reloads the entire page. Reopen the saved comparison, select the same breaking
change and saved analysis, then open its migration workflow and select the
original review session. The receipt must show the same task ID. Expand
**Exact proposal identity** to compare the plan ID and digest. The action to
create the task must no longer be available.

- [ ] Record all three commit IDs. Check the provider contract exports and consumer
      compatibility tests on those revisions, including the expected legacy break.
- [ ] Verify the rehearsal, browser flow, offline evaluation, security checks and
      container builds on the exact candidate. Record run links and image digests.
- [ ] Confirm the [local restore rehearsal](aws-staging-architecture.md#local-restore-rehearsal)
      recovered the paused workflow and preserved the newer source revision.
- [ ] Confirm the configuration rollback drill logged readiness 200 → 503 → 200
      and the completed source workflow at revision 4.
- [ ] Review any optional live evaluation separately with explicit cost approval.
- [ ] Before staging, obtain the [AWS decisions](aws-staging-architecture.md),
      verify environment approvals, secret injection, authenticated access and
      readiness, then exercise rollback and restore against disposable data.
- [ ] Record outstanding risks, recovery evidence and operator sign-off in #69.
      Keep release approval pending until the staging gates have evidence.

To check a recorded receipt against the candidate, copy all three full commit IDs independently from the reviewed handover. In Bash run `python backend/check_demo_receipt.py "$COPILOT_SHA" "$PROVIDER_SHA" "$CONSUMER_SHA" < demo-receipt.json`. Verify the original successful Actions run separately. Matching JSON alone cannot establish provenance.
