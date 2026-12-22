# AWS infrastructure foundation

This checkpoint prepares Terraform for one staging learning environment. It creates
two private ECR repositories (backend/frontend), a GitHub OIDC provider or reference
to an existing one, a narrowly scoped image-publishing role, and a monthly cost
budget with email alerts. Creating the PR or running CI creates **no AWS resources**.

AWS is the selected learning platform. This is partial delivery toward [#65](https://github.com/r-kovalenko/api-contract-copilot/issues/65),
not completion of deployment [#66](https://github.com/r-kovalenko/api-contract-copilot/issues/66).
Account, region, approved spending ceiling and alert recipient remain owner inputs.
The example 10 USD threshold is illustrative, not an approved budget.

## Architecture and next checkpoint

See the [staging architecture proposal](aws-staging-architecture.md) for the
concrete runtime topology, authentication boundary, recovery plan, costed options
and remaining owner decisions. It is a design for review, not deployed behavior.

```text
Now:   reviewed local Terraform -> ECR + IAM/OIDC + AWS Budgets
Later: protected GitHub staging job -> OIDC -> publish verified images to ECR
       ECS/Fargate -> private RDS PostgreSQL
       runtime secrets -> Secrets Manager; logs/alarms -> CloudWatch
```

The publishing role cannot provision infrastructure, change IAM, read secrets,
deploy ECS tasks, or delete images. Its only wildcard resource is the ECR login
token action, which AWS does not support scoping to a repository. Image permissions
are restricted to the two exact account/region/repository ARNs. No repository
policies grant cross-account access. ECR uses AES256 encryption, immutable tags,
basic scan-on-push and no forced deletion of nonempty repositories. Only untagged
images older than seven days expire; tagged releases remain available for rollback
and require deliberate cleanup as storage grows. A scan request alone is not a
deployment vulnerability gate; #66 must inspect findings before deployment.

The later hosting PR must specify TLS, authenticated single-user access, networking,
RDS backups/restore, migrations and rollback. The current unauthenticated preview
must not be exposed publicly. Provisioning ECS, RDS, ALB, NAT, runtime secrets or S3
is outside this foundation. Provider/consumer MCP hosting follows their transport
implementation. Existing GHCR CI publication remains active; #66 must document how
the tested image digest is promoted to ECR without silently rebuilding it.

## Review ECR basic scan evidence

After promotion, compare the destination digest with the verified GHCR digest
before using it below. Run separately for backend and frontend in the approved
region with a read-only identity allowed to describe scan findings. In Bash,
set REGISTRY to the expected account ID, COMPONENT to backend or frontend,
and DIGEST to the expected sha256 reference without the repository prefix.

```bash
set -o pipefail
aws ecr describe-image-scan-findings --registry-id "$REGISTRY" \
  --repository-name "api-contract-copilot-staging/$COMPONENT" \
  --image-id "imageDigest=$DIGEST" --output json --no-cli-pager |
  python backend/check_ecr_scan.py "$REGISTRY" "$COMPONENT" "$DIGEST"
```

Use the [full AWS CLI JSON response](https://docs.aws.amazon.com/cli/latest/reference/ecr/describe-image-scan-findings.html).
The offline checker requires a completed basic scan with explicit findings and
severity counts that agree. It accepts at most 16 MiB per image. It prints only
the component, digest, severity totals and blocking decision.

| Exit | Action |
| --- | --- |
| 0 | Review lower and undefined severities and retain the summary for this digest. |
| 1 | Stop for high or critical findings. Review affected packages privately, rebuild and rescan. |
| 2 | Stop for invalid input, missing evidence, pagination, unsupported format or wrong image. Check scan status and fetch again. |

Treat any pipeline failure as blocking. There are no automatic exceptions.
The checker cannot authenticate a saved report, verify its region or evaluate
enhanced scans. Obtain fresh results from the trusted account.
This command is a manual review step until staging delivery is wired up.
CI tests synthetic responses only. It never requests AWS credentials for these tests.

### Review both images for one release

Save fresh, complete basic scan responses for both components in restricted
files outside the checkout. Use the [candidate check](ci-cd.md#check-a-candidate-before-staging-review)
to supply the commit and verified GHCR digests directly. In Bash, set the CI
run ID, full commit SHA, account ID and paths to both files before running

```bash
set -o pipefail
python scripts/staging_preflight.py "$RUN_ID" "$COMMIT_SHA" |
  python backend/check_release_scans.py "$REGISTRY" \
    --backend "$BACKEND_REPORT" --frontend "$FRONTEND_REPORT"
```

Use the default JSON output from preflight. The pair check retains the source
commit, run and attempt with both sanitized summaries. Exit 1 blocks the pair
if either image has high or critical findings. Missing, swapped or inconsistent
evidence produces exit 2 without a partial summary. Stop on any pipeline failure.
The check assumes promotion preserved both digests. It trusts its input files
and stdin and does not verify AWS provenance or deployment approval.

The paired scan JSON includes severity_totals across both images and blocked_components for triage. Totals count findings per image, so a shared vulnerability can count twice. Any high or critical finding still blocks the pair.

### Fetch both scans directly

After promoting the images, use the AWS CLI v2 with the read-only scan review
role in a trusted shell. Set REGISTRY to the approved 12-digit AWS account,
AWS_REGION to its staging region, and MAX_AGE_HOURS to a positive whole number.
Use the numeric main CI run ID and matching full commit SHA from GitHub.

```bash
set -o pipefail
python scripts/staging_preflight.py "$RUN_ID" "$COMMIT_SHA" |
  python backend/check_release_scans.py "$REGISTRY" \
    --region "$AWS_REGION" --max-age-hours "$MAX_AGE_HOURS"
```

The checker validates both candidate references before requesting any reports.
It calls `aws ecr describe-image-scan-findings` by digest for each fixed staging
repository, with a 60-second timeout per command. It uses temporary files for
CLI output and prints only the combined review summary. No scan is started,
no image is copied and no infrastructure is changed.

Direct retrieval requires an explicit age limit and cannot be mixed with file
arguments. Exit 1 blocks high or critical findings. Exit 2 means the pair could
not be verified. Check CLI access, account, region, promotion and scan completion
before retrying. The checker trusts the configured AWS CLI and the candidate
input, so pipe directly from preflight. Regular CI uses simulated AWS responses.

### Enforce a review window

Append `--max-age-hours 24` to either Python scan checker to require both
[ECR timestamps](https://docs.aws.amazon.com/cli/latest/reference/ecr/describe-image-scan-findings.html)
to fall within the preceding 24 hours. Choose a positive whole number of hours
for your policy. In offline file mode the flag is optional. Without it, the output reports
`max_age_hours` and `verified_times` as null and no timestamp check runs.

When an age limit is set, each digest summary includes `verified_times` with
`imageScanCompletedAt`, `vulnerabilitySourceUpdatedAt` and the review clock
`checkedAt` in UTC. Compare both evidence times with the review time to audit
the decision. Recheck before deployment if the evidence has since expired.

The scan completion and vulnerability source update times may be Unix seconds
or ISO 8601 timestamps with an explicit offset. The checker uses the local UTC
clock and includes the exact age boundary. A future, stale, missing or invalid
time on either image stops the check with exit 2 and no partial summary.
Confirm clock accuracy and obtain updated evidence before retrying.

When reviewing a pair with an age limit, the checker revalidates both scans
after fetching and processing the second image. Both summaries use the same
final UTC `checkedAt`. If either scan or its vulnerability data expired while
the other image was being checked, the entire review fails without a summary.

## Validate without an AWS account

Install Terraform **1.17.3** from [HashiCorp releases](https://releases.hashicorp.com/terraform/1.17.3/)
and verify its published checksum. From the repository root:

```powershell
terraform -chdir=infra/aws/foundation fmt -check -recursive
terraform -chdir=infra/aws/foundation init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/aws/foundation validate
terraform -chdir=infra/aws/foundation test
```

Initialization downloads the pinned AWS provider; tests use a mocked provider and
synthetic account/email values. They do not require AWS credentials, call AWS APIs,
or exercise live IAM/billing behavior. CI runs these checks without secrets or OIDC
permission, and the required aggregate CI gate includes their result. Linux and
Windows provider hashes are committed in `.terraform.lock.hcl`. Version upgrades
are deliberate maintenance changes, not part of every feature PR.

## Before provisioning

1. Choose a dedicated learning account, region, budget and email recipient. Review
   the cost estimate below. Use AWS IAM Identity Center/SSO with temporary sessions
   for the operator; do not create permanent GitHub AWS access keys.
2. Confirm the GitHub `staging` environment requires owner review, permits only
   `main`, and excludes tags. The trust subject is exactly
   `repo:r-kovalenko/api-contract-copilot:environment:staging`, with audience
   `sts.amazonaws.com`. Environment-based subjects do **not** also constrain the
   branch in IAM; the GitHub environment rule is essential. Any workflow approved
   into this environment can assume the role if granted `id-token: write`.
3. Check whether the account already has the OIDC provider for
   `https://token.actions.githubusercontent.com`. If so, supply its ARN in
   `existing_github_oidc_provider_arn`; this stack will not own or delete it. Confirm
   its client ID list includes `sts.amazonaws.com`. Avoid importing an externally
   managed provider into this stack. If creating a new provider, keep it dedicated
   or transfer ownership before other stacks start sharing it.
4. The operator needs IAM OIDC/role/inline-policy lifecycle permissions, ECR
   repository/lifecycle/tag permissions, AWS Budgets management and STS identity
   lookup in the selected account. Obtain an approved bootstrap permission set;
   the generated GitHub publishing role deliberately cannot bootstrap itself.

## Plan and apply explicitly

The following commands are a future operator procedure, not something CI executes.
Run from the repository root after installing AWS CLI v2 and configuring an SSO
profile named `copilot-learning`:

```powershell
aws sso login --profile copilot-learning
$env:AWS_PROFILE = 'copilot-learning'
aws sts get-caller-identity
Copy-Item infra/aws/foundation/terraform.tfvars.example infra/aws/foundation/terraform.tfvars
notepad infra/aws/foundation/terraform.tfvars
```

Replace all example values. The provider checks `allowed_account_ids` against the
chosen account. Region and budget have no defaults. No passwords or API keys belong
in Terraform inputs. Then run:

```powershell
terraform -chdir=infra/aws/foundation init -input=false -lockfile=readonly
terraform -chdir=infra/aws/foundation plan -out=foundation.tfplan
# Review every planned resource, account, region, role permission and recipient.
terraform -chdir=infra/aws/foundation apply foundation.tfplan
terraform -chdir=infra/aws/foundation output
```

Applying a saved plan executes that reviewed plan without another confirmation;
run it only once you intend to create the listed resources. Discard and re-plan
after changing inputs. Verify both repositories, the trust policy, and all four
budget notifications in AWS. Check email delivery/subscriptions as instructed by
AWS. Mock tests cannot establish that real permissions or notification delivery work.

The outputs supply future GitHub **environment variables** `AWS_PUBLISH_ROLE_ARN`,
`AWS_REGION` and the ECR URLs. They are identifiers, not secret values. No publishing
workflow is enabled in this PR. Later jobs must run from main, reference `staging`,
request OIDC only in that job, and use a short session. Database/model secrets will
be injected from Secrets Manager into runtime containers; never into image builds
or frontend variables. See [credential handling](secrets.md).

## Manual staging scan review

Restrict the GitHub `staging` environment to main and require reviewer approval
before enabling access. Set its variables `AWS_SCAN_REVIEW_ROLE_ARN` and
`AWS_REGION` from Terraform outputs `scan_review_role_arn` and `aws_region`.
The dedicated read-only role uses a 15-minute OIDC session. No AWS keys are needed.

Once both published digests are present in ECR, open **Actions → Review staging
ECR scans → Run workflow** on main. Supply the successful main CI run ID,
its full lowercase commit SHA and the approved positive scan age limit in hours.
Review the selected commit and age limit before approving. The workflow checks
existing scans only. It cannot copy images, start scans or deploy.

Download `staging-scans-<run ID>-<attempt>` within seven days. High or critical
findings fail the job and retain the summary. Missing, stale or inconsistent
evidence fails without a report. Raw findings stay out of the artifact.

## State ownership

This small bootstrap uses Terraform's default **local state**. Keep one operator
and one checkout. State contains the budget recipient and infrastructure details;
`sensitive` redacts display, not storage. Store the checkout/state backup on an
encrypted, access-controlled disk. `.tfvars`, state, saved plans and `.terraform/`
are ignored; never upload them as CI artifacts, attach them to PRs, or print them
in shared logs. Keep an encrypted state backup after each apply. Losing state does
not remove resources: recover it or import resources before any further apply.

The [state-storage checkpoint](aws-state.md) provides a separate S3 bootstrap with
encryption, versioning, public-access blocking, scoped access and locking. Follow
its migration/recovery procedure before collaborative applies. Automated applies
still require a tracked backend and initialization checks. The image-publishing
role must not gain state or infrastructure-administration access.

## Cost estimate and limits

Planning and mocked tests create no AWS usage. This foundation has no running
compute, load balancer, NAT gateway, database or customer-managed KMS key.
Using AWS's published ECR example rate of **0.10 USD/GB-month**, 2 GB of retained
images would cost about **0.20 USD/month** for storage, before taxes and transfer.
Empty repositories incur no image storage charge. Cross-region/Internet transfers
and separately enabled features can add costs; do not assume Free Tier eligibility.
[ECR pricing](https://aws.amazon.com/ecr/pricing/)

AWS Budgets monitoring and notifications are free; this stack creates no budget
actions or scheduled budget reports. Actual-spend alerts fire above 50%, 80% and
100%, plus a forecast alert above 100%. The budget is **account-wide**, including
unrelated resources, so untagged charges cannot escape the filter. Alerts are delayed
notifications, **not a hard spending cap or automatic shutdown**.
[Budgets pricing](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/)

Prices checked December 3, 2026. Recalculate for the chosen region in the
[AWS Pricing Calculator](https://calculator.aws/) before provisioning. The future
ECS/RDS/network stack needs a separate estimate and owner-selected ceiling; this
foundation estimate must not be used as its operating-cost estimate.

## Teardown

Use the same SSO profile, checkout, region, inputs and state. First disable any
future publishing job. Review repository contents and references to tagged release
images; export anything needed and explicitly delete only unwanted images through
ECR. Terraform refuses to delete a nonempty repository (`force_delete = false`).
An account-shared OIDC provider passed by ARN is never deleted by this stack. If the
stack-created provider has since become shared, transfer its state ownership before
teardown rather than deleting it underneath other repositories.

```powershell
terraform -chdir=infra/aws/foundation plan -destroy -out=destroy.tfplan
# Inspect the complete destruction plan before executing it.
terraform -chdir=infra/aws/foundation apply destroy.tfplan
terraform -chdir=infra/aws/foundation state list
```

Verify in AWS that owned ECR repositories, role/inline policy, budget and (if owned)
OIDC provider are gone. Do not delete state first, set `force_delete = true`, or use
blanket account cleanup commands. A failed/partial destroy can leave billable image
storage; inspect the error, preserve state and retry the reviewed remaining plan.
Destroying the budget removes its alerts; retain a separate account budget if other
AWS resources remain. Delete saved plans and retire encrypted state backups only
after confirming teardown and your retention needs.

References: [GitHub OIDC on AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws),
[Terraform mocked-provider tests](https://developer.hashicorp.com/terraform/language/tests/mocking).

Staging preflight rejects repeated JSON keys in run metadata, publication records and handover jobs, including nested objects. Run IDs and job counts must be integers. If evidence is ambiguous, inspect the original CI run and regenerate the records before staging review.

The basic scan gate treats any non-null pagination token as incomplete, including malformed empty values. If enhancedFindings is present it must be an empty list. Fetch a fresh complete basic scan if either check fails.
