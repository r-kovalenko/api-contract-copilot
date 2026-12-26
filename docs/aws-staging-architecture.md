# AWS staging architecture and implementation plan

Status: **proposed design, not a deployed or approved spending plan**. This is the
architecture portion of #65, following merged foundation #142 and state-storage
#143. AWS is the selected learning platform. Account, region, monthly ceiling,
domain and operator identity remain unselected. Do not close #65 or provision the
stack until those decisions and this design are reviewed. #66 implements delivery;
#67 verifies rollback/recovery and container vulnerability policy.

## Recommended learning topology

Use one ECS Fargate service with the React/Nginx and FastAPI containers in the same
Linux x86 task, initially 1 vCPU / 2 GiB total. Desired count is one; rolling updates
may temporarily run two. Use existing tested image digests, not rebuilt releases.
This is a single-user staging environment with synthetic data, not a highly
available or multi-tenant service. Profile memory before changing task sizing.

```mermaid
flowchart LR
  Owner[Owner browser] -->|HTTPS 443| ALB[ALB: authenticate before forwarding]
  ALB <-->|Sign in| Cognito[Cognito: one admin-created user]
  ALB -->|8080, ALB security group only| UI[Nginx in Fargate task]
  UI -->|localhost:8000| API[FastAPI in same task]
  API -->|TLS 5432| DB[Private RDS PostgreSQL]
  ECR[ECR immutable images] --> Task[ECS task startup]
  Secrets[Secrets Manager] --> Task
  UI --> Logs[CloudWatch logs]
  API --> Logs
```

Use a dedicated VPC spanning two availability zones. The ALB uses public subnets.
For the initial cost-conscious design, the task also uses public subnets and a
public IPv4 address for outbound HTTPS; inbound access is restricted to the ALB
security group. RDS uses isolated database subnets in both zones and has no public
endpoint. No NAT gateway, bastion, SSH, or public database port is required. The
task's public address is not permission to reach its application ports directly.

Alternative: private task subnets with NAT gateways or the necessary VPC endpoints.
This is useful for further networking practice, but adds fixed cost and requires
an egress plan for model providers. Do not silently add it to the first estimate.
Containers within a Fargate task can communicate through localhost.
[AWS Fargate networking](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-task-networking.html)

## Single-user access and TLS

Application-side origin checks, database TLS enforcement and same-task proxy mode
are implemented in the [staging safeguards checkpoint](staging-application.md).
The infrastructure authentication and access controls below are still planned.

Use an owner-controlled hostname and an ACM certificate in the ALB's region.
Allow only HTTPS 443 from the owner's specified source CIDR initially; a changing
home IP requires updating that restriction. Port 80 may redirect to HTTPS but must
never forward to the application. Use a current AWS-managed TLS policy supporting
TLS 1.2/1.3, pinned and reviewed in the implementation.

Every HTTPS application rule, including `/api/*`, must authenticate with Cognito
before forwarding. Configure a dedicated user pool with self-sign-up disabled,
only the admin-created owner, and TOTP MFA. No social federation, guest identity,
anonymous fallback, or second user is permitted for this preview. Use an exact
callback URL for the staging hostname, a short session (proposed one hour), and an
explicit logout/session-expiry procedure. Never use an `allow` action for an
unauthenticated request. ALB target health probes are internal and do not justify
a public unauthenticated listener exception.
[ALB authentication](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/listener-authenticate-users.html)

The backend currently derives a fixed `COPILOT_LOCAL_PRINCIPAL`; it does not
authenticate HTTP clients. For this single-owner deployment, keep one configured
operator identity only behind the enforced ALB boundary. The task security group
must block direct requests and spoofed identity headers must not select principals.
Adding a second Cognito user requires application authorization work first.

Cookie authentication also requires CSRF protection on state-changing routes:
implement an exact configured Origin check and reject missing/foreign origins for
browser mutations, with a documented protected automation path if later needed.
Do not rely on CORS or ALB login alone. Add tests for unauthenticated writes,
cross-origin submissions, direct task access, expired sessions and revoked users.
Document the maximum remaining session lifetime after user revocation. These
controls are deployment prerequisites, not capabilities already present in the app.

## Network rules and service configuration

| Boundary | Required rule/configuration |
| --- | --- |
| Internet to ALB | Owner CIDR to 443; optional 80 redirect only |
| ALB to task | TCP 8080, source ALB security group only; target type `ip` |
| Task to backend | Same-task localhost:8000; no inbound security-group rule for 8000 |
| Task to database | TCP 5432 to database security group; DB accepts only task/migration groups |
| Task outbound | HTTPS 443 for ECR, AWS APIs and opt-in model endpoints; DNS through VPC resolver |
| ALB outbound | Task 8080 plus required HTTPS identity-provider calls |
| Database routes | Local VPC routing only; no Internet gateway/NAT default route |

The proposed 8080 hop is plaintext within the VPC, restricted by security groups;
TLS terminates at ALB. If end-to-end encryption is required, add task-side HTTPS
and revise health checks before deployment. Database traffic must use certificate-
verified TLS (`sslmode=verify-full`) and the appropriate RDS CA bundle.

Set `COPILOT_PROXY_MODE=staging` for the colocated ECS frontend. The
[proxy smoke test](staging-application.md#reproduce-validation) checks the fixed
`127.0.0.1:8000` upstream, health responses, body limit and SSE delivery.
Compose keeps its `backend:8000` upstream. Verify the ALB idle timeout with the
live heartbeat before enabling staging traffic.

Use `/api/health` for process liveness and `/api/ready` through Nginx for target
readiness after migrations. Both existing routes must stay free of secrets. Keep
service deployment circuit-breaker rollback enabled; readiness must fail for an
unreachable database or wrong migration revision. Default model/embedding behavior
stays offline/fake until explicit live opt-in and a separate provider budget.

## PostgreSQL, secrets and persistence

Start with a supported RDS PostgreSQL 17 minor release and verify the required
pgvector extension before choosing it. Proposed learning size: Single-AZ
`db.t4g.micro`, 20 GiB gp3. Memory, CPU credits and query latency must be measured;
this is a starting size, not a performance claim. Pin the selected version and set
a reviewed maintenance window. Keep encryption and deletion protection enabled.
Do not enable unbounded storage autoscaling; if enabled, set an explicit maximum
consistent with the approved budget.

Use separate application and migration database roles. The runtime role must not
be the RDS master user or own schema changes. Bootstrap extensions/roles through a
separately approved administrative step. Keep runtime and migration credentials in
Secrets Manager. Generate/store secret values outside Terraform state and inject
only secret ARNs into task definitions; never put plaintext values in plans,
workflow inputs, image layers, browser bundles or logs. Rotation requires refreshing
running tasks and verifying connections; environment injection is not live rotation.

Separate IAM identities: bootstrap/operator, image publisher, deployment role,
ECS execution role and application task role. Execution roles get only required
image pulls, log writes and exact startup secret ARNs. Task roles get only AWS
API access the application actually uses. The deployment role may pass only its
explicit execution/task roles; no wildcard IAM administration. The existing ECR
publisher and Terraform state policy remain separate.

All durable project, contract, document, workflow and approval data stays in RDS.
Container-local comparison/search temporary files are disposable. Demo evidence
must be pinned/read-only and packaged or mounted explicitly; do not assume a local
developer checkout exists in ECS. S3 uploads and hosted MCP transports remain
separate features until their actual storage/transport paths are implemented.

## Backups, recovery and rollback

Proposed staging targets: RPO no more than 15 minutes and RTO within two hours.
These are goals to verify, not guarantees. Configure seven-day automated RDS backup
retention and a final snapshot on deliberate deletion. Maintain a manual snapshot
before risky migrations. Single-AZ outages may exceed the target; upgrade the
topology if measured requirements demand it.

Restore drills must create a separate RDS instance from the selected recovery
point, verify schema/pgvector and synthetic record counts, check workflow/approval
state, then switch the application secret/endpoint and redeploy. Keep the original
database until verification and a documented retention decision. Record actual
recovery times and the latest restorable time. Terraform state versions do not
back up database contents. [RDS recovery](https://docs.aws.amazon.com/AmazonRDS/latest/gettingstartedguide/managing-backup-restore.html)

### Verify the restored ECS service

After rollback settles, save a fresh ECS describe-services response for the staging service. In Bash run `python backend/check_rollback_service.py "$SERVICE_ARN" "$ROLLBACK_TASK_ARN" < service.json` with the independently selected service and task definition ARNs. Expect one completed primary deployment with one running task and no pending tasks. Verify target health and data separately.

### Check a proposed image rollback

Rollback review reports `commits_to_roll_back` from the GitHub comparison. It requires a positive ahead count, zero behind and an exact ancestor match. Duplicate JSON fields and contradictory counts stop review. The count measures Git history, not database migrations.

With authenticated GitHub CLI read access, run from the repository root using
two successful main CI run IDs and full lowercase commit SHAs.

```sh
python scripts/rollback_preflight.py CURRENT_RUN CURRENT_SHA TARGET_RUN TARGET_SHA
```

This read-only command verifies both publication pairs and checks GitHub commit
ancestry. It rejects missing evidence, reversed or divergent history and identical
image pairs. A single component may change. Keep the complete pair together.
The output identifies GHCR candidates only. Match them to the deployed task and
previous healthy ECR digests, verify availability and current scan results, and
confirm schema compatibility before operator approval. No deployment or database
operation runs.

### Local restore rehearsal

The backend container job runs this drill before publishing its image. To repeat
from the repository root in Bash with Docker Linux containers and OpenSSL, run

```sh
docker build -t copilot-recovery-test backend
bash scripts/rehearse_restore.sh copilot-recovery-test
```

The script starts two disposable PostgreSQL 17 servers with pgvector and no
external network or published ports. It migrates only the source, seeds a
synthetic project, session and paused workflow, and takes a logical backup.
It advances the source workflow before restoring the archive transactionally
into the empty second server. The backend image checks migration heads,
pgvector and the saved workflow. Expect source revision 4 and restored revision 3.
The reported time covers restore and initial read verification. Next the backend
commits a new synthetic session linked to the restored project. Separate database
connections verify two sessions on the restored copy and only the original session
on the source. This write check runs only on the disposable rehearsal databases.

The same script then tests a failed configuration rollout. It resolves the built
backend to its local image ID once and starts three successive containers against
the source server. The first uses the correct database, the second requests a
nonexistent database, and the last restores the known-good configuration. Expect
HTTP 200 for liveness throughout and **200 → 503 → 200** for readiness. The
failure must return the sanitized database error. A crash or timeout fails the
drill. Both healthy instances must read the seeded project through the API.
The source workflow must remain completed at revision 4 without a database rewind.

Finally, a separate empty database on the disposable source server receives
all migrations through the immediate predecessor of the image's single Alembic
head. The drill verifies the revision and inserts a synthetic project. Expect
liveness 200 and readiness 503 while the schema is behind. After migrating
forward to head, readiness must return 200 and the API must read that same
project. Neither the original nor restored database is downgraded.

Failed startup, dump, restore or validation stops the job. The exit trap removes
the API and disposable databases and their anonymous volumes. After a hard interruption,
inspect Docker for leftover drill containers before retrying. No external database
URL is accepted and no archive is uploaded. This exercise leaves RDS point-in-time
recovery, approval replay, live cutover, cross-version image compatibility,
ECS rollback and staging RPO/RTO unverified.

For code rollback, retain the previous task definition and both image digests.
Use backward-compatible expand/contract migrations so the previous release still
runs. A failed migration blocks rollout; restarting old containers does not undo
schema/data changes. Do not automatically run Alembic downgrade or restore a
snapshot over current writes. Freeze writes and review recovery when rollback
requires data restoration.

## Costed options for review

No region or spending ceiling is approved yet. The following is a **reference
scenario in us-east-1**, 730 hours/month, one Linux x86 1-vCPU/2-GiB task, low traffic,
one Single-AZ database, and no paid model calls. It is not a live AWS quote.
Rates/examples checked December 4, 2026; reprice the selected region and sizes.

| Item | Reference calculation or allowance | USD/month |
| --- | --- | ---: |
| Fargate CPU/memory | 730 × 3600 × (0.000011244 + 2 × 0.000001235) | 36.04 |
| ALB fixed hours | 730 × 0.0225 | 16.43 |
| ALB capacity | Illustrative average 1 LCU × 730 × 0.008; usage can exceed this | 5.84 |
| Public IPv4 | Baseline two ALB addresses plus one task × 730 × 0.005; extra tasks/ALB scaling add addresses | 10.95 |
| RDS instance | Planning allowance pending regional instance quote | 15–30 |
| Database storage/backups | Planning allowance; retained snapshots can grow | 3–6 |
| ECR/S3 state, secrets, logs, DNS/auth usage | Planning allowance for a tiny synthetic environment | 5–10 |
| **Reference envelope** | Rounded; excludes items below | **95–120** |

The first four lines use published AWS examples: [Fargate](https://aws.amazon.com/fargate/pricing/),
[ALB](https://aws.amazon.com/elasticloadbalancing/pricing/), [IPv4](https://aws.amazon.com/vpc/pricing/).
The other lines are explicit planning allowances, not verified unit prices; obtain
an [RDS quote](https://aws.amazon.com/rds/postgresql/pricing/) and a saved
[AWS Pricing Calculator estimate](https://calculator.aws/) before approval.
Exclude taxes, domain registration, Internet/cross-AZ transfer, extra backup retention,
CPU-credit charges, deployment overlap, enhanced scanning and live model usage from
that reference envelope; add them where applicable. Do not count on Free Tier.

| Option | Tradeoff and decision |
| --- | --- |
| Fargate + ALB + RDS, restricted public task | Recommended learning target above; exercises managed containers/IAM/database with no NAT fixed charge |
| Private tasks + NAT/endpoints | More network isolation; add regional NAT/endpoint hourly, address and processing charges to the same base; not selected |
| Local Docker between short AWS sessions | Lowest idle exposure; teardown compute/network resources deliberately while retaining paid data/state backups as needed |
| EC2/Compose staging | Alternative if the ECS estimate exceeds the ceiling; adds OS patching, host security and backup ownership; needs its own design/quote |

Scaling ECS to zero does not stop ALB, RDS, IP, snapshot or storage charges. Paused
resources are not equivalent to teardown. Configure account-wide budget alerts and
review billing during the first week; alerts are not a hard spending cap. A proposed
ceiling must leave headroom above the saved estimate and is an owner decision.

## Ordered implementation and acceptance

1. **Finish #65 decisions:** owner chooses account, region, ceiling, hostname,
   source CIDR/operator and accepts topology, encryption boundaries and recovery
   goals. Save a regional cost estimate. Keep this issue open until then.
2. **Access-ready application PR:** staging Nginx upstream, CSRF/origin enforcement,
   DB TLS configuration and negative tests; no public rollout yet.
3. **Runtime infrastructure PR:** VPC/subnets/security groups, ALB/Cognito/ACM,
   RDS/secret references, logs, roles and ECS definitions with mocked tests.
   No generated secret values committed or stored in Terraform state.
4. **Gated delivery (#66):** verify successful main CI and exact GHCR digests;
   copy/promote the tested images to ECR and verify destination digests. Pin both
   digests in the task definition. Serialize staging jobs, require environment
   review, run a bounded one-off migration task, deploy, await readiness and execute
   authenticated smoke tests. Stop on any failure; no bypass of the CI gate.
5. **Operational proof (#67):** unauthorized and direct-IP access denied; cross-
   origin mutation denied; owner workflow succeeds; missing secret and DB outage
   fail safely; image scanning policy enforced; restore and rollback drills succeed.
   Capture sanitized evidence and verify costs. No claim of readiness before this.

Record deployment SHA/digests, task revision, migration revision, successful run,
health results and rollback target. Never attach credentials, cookies or raw state
to evidence artifacts. Use bounded log retention (proposed seven days), redaction,
and alarms for no healthy targets, task restarts, API 5xx and RDS storage/CPU pressure.

## Decision record to complete

| Decision | Current state |
| --- | --- |
| Cloud | AWS, selected by owner |
| Infrastructure prerequisites | Foundation #142 and state-storage #143 merged; not provisioned |
| Account / deployment region | Pending; us-east-1 is a pricing reference only |
| Monthly ceiling / alert recipient | Pending; no example amount is an approval |
| Topology and network tradeoff | Proposed above; owner review pending |
| Hostname / operator / allowed CIDR | Pending; do not put secrets or personal details in the public PR |
| RPO/RTO and backup retention | Proposed above; owner acceptance and drill pending |
| Provisioning authorization | Not granted by this document or PR |

### Check snapshot metadata before a recovery drill

Use a fresh JSON response from RDS describe-db-snapshots for one snapshot.
Supply the independently recorded snapshot ARN, source DB instance identifier
and maximum acceptable age in hours. In Bash run
`python backend/check_restore_snapshot.py "$ARN" "$DB_INSTANCE" "$MAX_HOURS" < snapshot.json`.
The offline check requires encrypted, available PostgreSQL metadata and a
timezone-aware creation timestamp. It cannot prove KMS access, data integrity
or restore success. Verify these on an isolated restored instance.

### Recovery timing in CI

The successful backend container drill appends whole seconds for archive restore
through backend verification, configuration rollback after the outage probe,
and forward migration through the readiness probe. The measurements include
local container overhead. Record actual staging recovery times separately.

### Failed restore rehearsal

Before timing a clean restore, the local rehearsal creates a conflicting workflow table on the disposable target. It requires the expected conflict, checks that project and session tables were rolled back and verifies the original marker row. Only then does it remove the fixture and retry the same archive. This checks PostgreSQL transaction behavior locally. A staging snapshot recovery exercise is still required.

### Migration review during rollback

The rollback preflight reports `migration_changes` for the comparison between the target and current release. `changed` flags Alembic paths including removed files and the original paths of renames. `unknown` calls for a manual diff when file evidence is missing, incomplete or reaches the conservative 300-file threshold without a match. `none_observed` means only that the returned paths showed no Alembic changes. Always inspect the deployed revision and test the older image against that schema before switching traffic. The check never runs a downgrade.

### Compare estimates before choosing a host

Run this offline example from the repository root. The numbers are synthetic.
Replace them with reviewed figures for the same region and month.

```sh
python scripts/staging_budget.py --ceiling 100 --option public-ecs 50 0.06 730 10 --option short-sessions 30 0.08 40 5
```

Each option takes a name (`public-ecs`, `private-ecs`, `short-sessions` or
`ec2`), fixed monthly USD, combined active hourly USD, active hours and
additional monthly USD. Include retained storage and other idle charges in
fixed costs even at zero hours. Include usage allowances, taxes and overlap in
extras without double counting. Use up to eight decimals for hourly rates and
two for other inputs. Totals round up to cents. The example produces $103.80
and $38.20. Max whole hours is the total affordable runtime after fixed
costs and extras, rounded down and capped at 744 hours. The example gives
666 and 744 hours respectively. Use the actual month length if shorter.
Over at idle means even zero active hours exceed the ceiling. Record the estimate date, region, quote link and the resulting
table for owner review. The tool has no AWS access and enforces no spending cap.

After single-task rollback settles, obtain the replacement task IPv4 address from ECS and fresh unfiltered describe-target-health JSON for the staging target group. Run `python backend/check_rollback_target.py "$TASK_IP" < health.json` in Bash. Multiple targets, draining tasks and active overrides require further review. This offline check cannot verify the task revision or replace authenticated smoke tests.
