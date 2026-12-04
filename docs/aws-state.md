# AWS Terraform state storage

This is the next preparation step after the [AWS foundation](aws-foundation.md).
`infra/aws/state-bootstrap` defines a dedicated S3 bucket and an unattached
state-access IAM policy. No resources are created by CI or this PR. Account, region,
cost approval and live credentials are still owner inputs. ECS/RDS deployment and
the remaining hosting decisions in #65/#66 are separate work.

## Controls and ownership

The bucket blocks all public access, disables ACLs, uses AES256 server-side
encryption, denies HTTP, and retains previous object versions. Terraform refuses
bucket destruction (`prevent_destroy`) and never forcibly empties it. There is no
expiration rule: recovery versions must not disappear unexpectedly. Review retained
storage periodically. These controls do not protect against an account administrator
changing policy or deleting versions outside Terraform.

The bootstrap's own state remains local on an encrypted, access-controlled disk;
keep its encrypted backup separately. Do not store its only state copy in the bucket
it manages. Foundation state can move to the bucket after bootstrap. Only Terraform's
`default` workspace is supported; use separate reviewed keys/policies for other
stacks. This does not automatically enable remote state for every checkout.

The generated IAM policy is **unattached**. Assign it through an approved operator
role/Identity Center permission set, separately from infrastructure-management
permissions. It permits listing the exact foundation state/lock paths, reading and
writing the state, and reading/writing/deleting its lock. It cannot delete state,
read other keys, restore historical versions, or administer the bucket. Do not attach
it to the GitHub ECR publisher: application image jobs must not read Terraform state.
Recovery needs a separately authorized operator with version access. Backend locking
uses S3's `.tflock` object; there is no DynamoDB table.

## Validate offline

From the repository root, using the pinned Terraform version from the foundation:

```powershell
terraform -chdir=infra/aws/state-bootstrap init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/aws/state-bootstrap fmt -check -recursive
terraform -chdir=infra/aws/state-bootstrap validate
terraform -chdir=infra/aws/state-bootstrap test
```

CI validates both Terraform stacks with mocked AWS providers. Initialization downloads
the provider; tests require no AWS credentials. Tests cover storage protections,
transport policy, scoped state/lock permissions, backend settings and invalid inputs.
They cannot prove live IAM enforcement, locking contention or restoration.

## Bootstrap later, after cost/account review

Use the same dedicated learning account and region as the foundation. Log in with
AWS SSO and verify `aws sts get-caller-identity` before running these future operator
commands. Do not use permanent credentials in input files or backend configuration.

```powershell
$env:AWS_PROFILE = 'copilot-learning'
aws sso login --profile copilot-learning
aws sts get-caller-identity
Copy-Item infra/aws/state-bootstrap/terraform.tfvars.example infra/aws/state-bootstrap/terraform.tfvars
notepad infra/aws/state-bootstrap/terraform.tfvars
terraform -chdir=infra/aws/state-bootstrap init -input=false -lockfile=readonly
terraform -chdir=infra/aws/state-bootstrap plan -out=bootstrap.tfplan
# Review account, region, bucket, permissions and costs before applying.
terraform -chdir=infra/aws/state-bootstrap apply bootstrap.tfplan
terraform -chdir=infra/aws/state-bootstrap output
```

The bucket name contains account and region. If it already exists, stop and confirm
ownership/state rather than changing names or importing an unknown bucket. The operator
needs approved S3 bucket configuration and IAM policy lifecycle permissions; the
generated state-access policy cannot bootstrap these resources. Applying a saved
plan executes immediately: run only when you intend to provision its resources.

## Migrate foundation state

First stop other Terraform operators/jobs. Preserve an encrypted copy of the complete
current local foundation state and bootstrap state. Check that the target key has
no unrelated state. Compare the bootstrap output with every backend setting below.

```powershell
Copy-Item infra/aws/foundation/backend.tf.example infra/aws/foundation/backend.local.tf
Copy-Item infra/aws/foundation/backend.hcl.example infra/aws/foundation/backend.local.hcl
notepad infra/aws/foundation/backend.local.hcl
terraform -chdir=infra/aws/foundation init -migrate-state -backend-config=backend.local.hcl
terraform -chdir=infra/aws/foundation state list
terraform -chdir=infra/aws/foundation plan -lock-timeout=60s
```

Replace sample account/bucket/region values. Keep `encrypt = true` and
`use_lockfile = true`. Review the interactive migration prompt; never force-copy
over unexpected remote state. Compare the resulting resource list with the backup
and require a no-change plan before resuming work. If this is a fresh foundation
with no state, use normal `init -backend-config=backend.local.hcl` instead.

`backend.local.tf` and `backend.local.hcl` are ignored local configuration, not secrets
stores. Every new operator checkout must install those files with matching settings
**before** planning; otherwise Terraform defaults to local state and may propose
duplicate resources. Future automated applies require a tracked backend configuration
and explicit initialization checks. This PR enables no automated applies.

An already remotely initialized checkout must initialize its configured backend;
`-backend=false` is intended for fresh CI validation and is not a migration command.
Never use `-reconfigure` as a substitute for migrating an existing state. Do not
commit state, pull its contents into logs, or upload plans/backups to CI artifacts.

## Recovery and lock contention

If a lock is held, wait with `-lock-timeout=60s`; identify the owner before retrying.
Do not disable locking. A stale lock may be force-unlocked only after confirming no
writer remains and matching the exact lock ID. This guide deliberately does not
automate forced unlocks or direct lock-object deletion.

For accidental state corruption/deletion: freeze all writers, preserve the current
state/object and relevant version IDs, and use an authorized recovery operator to
retrieve the selected prior S3 version into an encrypted local recovery directory.
Check its lineage, serial and managed resource IDs against the actual environment.
Use Terraform's reviewed state-recovery procedure with locking; do not blindly force
an older state over infrastructure that changed since that version. After restoration,
run `state list` and a refresh-only plan, then a normal plan; resolve discrepancies
before applying anything. Test recovery against disposable synthetic resources before
relying on this backend for a deployed app. A bucket version is a state backup, not an
RDS data backup.

## Cost and retirement

S3 bills retained bytes across **all** versions, plus requests and applicable transfer.
No DynamoDB table or customer-managed KMS key is added. For a planning workload of
100 versions at 1 MiB each, retained state is about 0.098 GiB; multiply that by the
selected region's S3 Standard rate and add request/transfer charges. Recalculate at
[S3 pricing](https://aws.amazon.com/s3/pricing/) before provisioning; do not assume
Free Tier coverage or treat the foundation's ECR estimate as including this bucket.
The account-wide foundation budget includes this spending but is not a hard cap.

Keep the bucket while any stack uses it. To retire, freeze writers, back up state and
versions, migrate each backend to its reviewed replacement (or local backend), and
verify no-change plans. For foundation's return to local state, replace the local S3
backend declaration with the following, run `terraform init -migrate-state` in
that directory, and verify the resulting local state before removing remote copies.
Keep the bootstrap state throughout.

```hcl
terraform {
  backend "local" {}
}
```

Bucket destruction is intentionally blocked. A separate reviewed retirement change
must remove `prevent_destroy` only after migration and retention decisions. An
authorized operator must explicitly retire all object versions and delete markers
before Terraform can delete the empty bucket. Do not use forced bucket emptying,
delete state first, or remove lifecycle protection as an ordinary setup step.

Reference: [Terraform S3 backend configuration and permissions](https://developer.hashicorp.com/terraform/language/backend/s3).
