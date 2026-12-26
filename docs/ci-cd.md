# Continuous integration and delivery

Every repository runs GitHub Actions on pull requests and pushes to `main`, and supports manual validation. CI requires no external API keys. Python 3.12 and Node.js 24 are the baseline runtimes.

## Checks and artifacts

Python: install locked dependencies, run Ruff lint and format checks, run pytest with coverage and JUnit output. Main frontend: `npm ci`, TypeScript checks, Vitest, and a production build. Containers: build each Dockerfile and check its HTTP endpoint. The final `CI` status fails if any prerequisite fails or is cancelled/skipped.

Python coverage and JUnit results are saved as Actions artifacts. Coverage is reported without an artificial starter threshold; broader tests and a meaningful threshold belong to feature implementation.

## Delivery

A push to `main` publishes images only after the tests and each container's smoke check pass. Commit-SHA tags identify the build, but registry tags can move.

- `ghcr.io/r-kovalenko/api-contract-copilot-backend:<sha>`
- `ghcr.io/r-kovalenko/api-contract-copilot-frontend:<sha>`
- `ghcr.io/r-kovalenko/api-provider-demo:<sha>`
- `ghcr.io/r-kovalenko/api-consumer-demo:<sha>`

Registry authentication uses the job-scoped GitHub token. Pull requests build and test but do not log in or publish. Newly created GHCR packages may be private even when the source repository is public; authenticate to pull them or explicitly change package visibility if public distribution is desired.

Container publication is continuous delivery, not deployment to a running server. No hosting service, production environment, billing resource, or deployment credential is configured. The deployment issue covers host selection, staging approval, database migrations, health checks, and rollback to a known image digest.

## Publication evidence for staging

For the Copilot backend and frontend, CI saves the Docker image ID from the
running smoke container. After publishing, it pulls the commit tag, requires
one matching GHCR repository digest, pulls that immutable reference and checks
its local image ID against the saved ID. Docker errors, missing or ambiguous
digests and mismatches fail the container job. A failed check can leave a tag
in GHCR. Do not promote it.

### Check a candidate before staging review

Use Python 3.12 and an authenticated GitHub CLI (`gh` on PATH) with read access
to Actions. From the repository root, replace the two arguments with the numeric
CI run ID from its Actions URL and the full lowercase SHA you intend to release.

```sh
python scripts/staging_preflight.py RUN_ID COMMIT_SHA
```

The command reads the Copilot repository on github.com. It checks the workflow
path, source repository, main push, successful completion and exact commit before
downloading both records into temporary directories. It checks the run again
afterwards to catch reruns. Success prints one JSON object with the commit, run,
attempt and two digest references. An incomplete run, expired artifact, missing
access or mismatched pair exits nonzero without printing a partial candidate.
Recheck the intended SHA and run, then retry after CI finishes. If evidence has
expired, obtain a fresh complete main publication. A historical successful run
can also be checked for rollback. This command does not check current registry
availability, contact AWS, verify signatures or grant deployment approval.

### Draft the release handover

In GitHub **Actions → Review release candidate → Run workflow**, select
`main`. Enter the numeric run ID of a successful main push to CI and its
full 40-character lowercase commit SHA. The review runs current main code
against the selected build's records. Historical runs must include the current Python and container
evidence steps. Links cover both runtime checks, staging startup, proxy and
PostgreSQL recovery. These CI rehearsals leave live staging approval pending.
The same attempt must include successful secret scanning, both dependency
audits and both CodeQL jobs. Follow their links to review findings and
exceptions. A passing audit can include an approved exception.
The handover also links both demo commits pinned in the selected SHA's CI
workflow and requires both checkout steps to have succeeded. If the fixed
checkout block format changes, update the reader and its tests together.
The workflow skips other branches and forks. It uses read-only repository
and Actions access, with no AWS identity or protected environment credentials.

Download `release-review-<review run ID>-<attempt>` within seven days and
extract both files. From the repository root, run
`python scripts/verify_handover.py PATH_TO_EXTRACTED_FOLDER SUMMARY_SHA256`.
Copy the lowercase digest from the original GitHub job summary. The command
checks both files, rejects renamed entries and empty or oversized drafts,
and exits with code 2 on failure. It does not grant release approval.

For a manual check, run `sha256sum -c handover.sha256` from that directory
or `Get-FileHash .\handover.md -Algorithm SHA256` in PowerShell. Compare the
digest to the **original review run summary** before using the draft. A
checksum alongside the file alone cannot authenticate its origin. If the
values differ, discard the copy and verify the source run. A failed check publishes no handover. Check the source
run, SHA and artifact retention before retrying. This is a draft for review.
It does not promote images, approve a deployment or change staging.

Run the same check with the optional Markdown output before artifacts expire.

```sh
python scripts/staging_preflight.py RUN_ID COMMIT_SHA --handover
```

The draft includes the tested GHCR pair and links to the successful offline
evaluation, MCP regression and browser walkthrough for that attempt. Missing,
ambiguous, renamed or skipped required steps stop generation. The checker
rejects incomplete job lists and supports up to 100 jobs per attempt.
Without the flag, the command still prints JSON.

Save the output from a successful run in a restricted release record.
Complete the open checklist with sanitized evidence and explicit owner approval.
The command does not update issues, verify staging, or sign off a release.

### Manual inspection

Open a successful main push in Actions. Download both `publication-backend-N`
and `publication-frontend-N` for the same run and attempt N within seven days.
Each contains a separate `publication.json`. Check the run ID, attempt, component
and full commit against the trusted run. Use the `image` field containing
`@sha256:` for promotion. The local `tested_image_id` is for comparison only.
If a partial rerun leaves no matching pair, rerun all jobs before promotion.

These records are unsigned. They provide evidence for #66 and do not authorize
deployment. Staging still needs protected approval, scanning, verification of
the ECR destination digests and health checks. Retain the previous verified
pair separately with the task definition for rollback.

## Dependency updates

Use Python 3.12 to update locks from each Python project directory:

```sh
python -m pip install pip-tools
pip-compile --upgrade --output-file=requirements-runtime.txt pyproject.toml
pip-compile --upgrade --extra=dev --output-file=requirements-dev.txt pyproject.toml
```

Run the full checks after updates and commit the lock changes together. Frontend updates must include `package-lock.json`. Actions updates must retain full commit pins.

## Branch workflow

Work through pull requests and require the final `CI` check before merging. Squash merges keep history concise. The solo-owner workflow does not require a second person's PR review. Protected `staging` and `production` environments are prepared for future deployment; jobs accessing their credentials require owner approval. Hosting is not configured.

## Security checks and credentials

CI calls the reusable security workflow before building or publishing containers. It scans Git history with Gitleaks, Python code with Bandit, locked dependencies with pip-audit/npm audit, and Python/TypeScript with CodeQL. Weekly runs check for newly disclosed vulnerabilities. See [the security baseline](security.md) for blocking thresholds and CodeQL triage requirements.

Security tools are locked separately in `security/requirements.txt`. Regenerate from the repository root with:

```sh
pip-compile --allow-unsafe --strip-extras --generate-hashes --output-file=security/requirements.txt security/requirements.in
```

GitHub environment secrets are prepared as described in [credential handling](secrets.md). Ordinary CI has no application credentials. The manual configuration check verifies presence only, after environment approval; it does not deploy or make paid API calls.

Publication requires positive decimal run and attempt IDs. After checking the immutable image against the smoke test, CI pulls the commit tag again. A changed or ambiguous digest stops evidence generation. This is a point-in-time check. Deploy by the recorded digest.

The release handover requires a passing frontend build and links to the successful mocked AWS security tests for both foundation and state-bootstrap. Older runs missing those jobs cannot supply a complete handover. These checks do not establish that staging was deployed.

After collecting handover links the reviewer rechecks the source run. A new attempt, changed commit or loss of successful status stops the draft. Wait for the current attempt to finish and repeat review.

For dependency review run `python backend/release_inventory.py > inventory.json` at the candidate commit. It lists Python runtime pins with platform markers and non-development npm packages with available license metadata. Review licenses separately, including Python packages, container bases and oasdiff. This inventory does not prove which packages shipped.

Release handovers link both image publication and digest verification steps for each container. The selected main run must show successful publication after the required smoke checks, followed by digest verification. Missing or ambiguous steps stop the draft.
