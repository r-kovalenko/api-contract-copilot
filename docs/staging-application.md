# Staging application safeguards

This checkpoint implements the application prerequisites from the
[AWS architecture](aws-staging-architecture.md). It does not deploy AWS resources,
authenticate users, or make direct public access safe. ALB/Cognito authentication,
task security groups, the single-owner access boundary, secrets delivery and live
deployment verification remain required in #66.

## ECS container template

Use `infra/aws/staging-containers.example.json` as the containerDefinitions
fragment for a Fargate task using awsvpc. Replace both image placeholders
with verified ECR digest URIs, HTTPS_ORIGIN with the approved origin and
DATABASE_SECRET_ARN with the Secrets Manager reference. Supply an independently
populated rds-ca volume containing rds.pem. The task also needs execution IAM,
resource sizing and network controls. Run migrations separately before startup.
Nginx waits for backend readiness. Only expose port 8080 to the authenticated ALB.
The fragment alone cannot be registered as a task.

## Backend configuration

| Runtime variable | Local behavior | Staging/production requirement |
| --- | --- | --- |
| `APP_ENV` | Unset or `local` keeps the existing local preview | Explicit `staging` or `production`; unknown/empty values fail |
| `COPILOT_PUBLIC_ORIGIN` | Not required | One canonical HTTPS DNS origin, e.g. `https://staging.example.com` |
| `COPILOT_DB_CA_FILE` | Not required | Absolute path to a readable, valid PEM CA bundle mounted in the backend/migration container |
| `DATABASE_URL` | Existing PostgreSQL configuration | PostgreSQL URL with username, password, database and actual database DNS host, injected at runtime |

Deployment task definitions must set `APP_ENV` explicitly; the application cannot
infer that an unset local configuration is exposed to the Internet. Existing Compose
does not forward these deployment variables and remains a local-only preview.
Restart processes after changing these settings; middleware and connection pools
are initialized and cached during a process lifetime.

## Missing migration metadata

If the image has no Alembic revisions or cannot read its migration directory,
readiness returns 503 before connecting to PostgreSQL. Liveness stays available.
Verify the packaged migration files before retrying a rollout.

## Startup and missing secrets

In staging and production, FastAPI validates the database configuration during
ASGI startup. Keep lifespan enabled. An absent or malformed URL, missing credentials
or invalid CA stops startup before the API serves traffic. The API and online
Alembic commands require their own complete `DATABASE_URL` values. Use separate
runtime and migration roles. Compose settings such as `PGHOST` and
`POSTGRES_PASSWORD` cannot replace a missing deployed secret.

Percent-encode special characters in credentials and specify the port after the
host if needed. Query parameters named `user`, `password`, `passfile`, `dbname`
or `port` are rejected in deployed URLs. Correct the secret or mount and restart
the affected process. Never copy the URL into logs or release evidence.

Creating the engine does not contact PostgreSQL or authenticate the password.
With valid configuration, an outage or rejected login leaves liveness available
and returns HTTP 503 from readiness. Gate traffic on readiness. These checks
do not provision Secrets Manager or confirm the permissions of a database role.

## Origin checks

In deployed mode, every HTTP method except GET, HEAD and OPTIONS requires exactly
one `Origin` header equal to the configured origin. Missing, duplicate, `null`,
foreign, HTTP and noncanonical origins receive a generic 403 before request body
parsing or route execution. `Host`, forwarded-host headers and Referer are not
fallbacks. No wildcard, URL credentials, paths, query strings, explicit ports or
trailing slash are accepted in the configured origin. Invalid configuration prevents
ASGI startup rather than silently disabling protection.

The browser sends Origin on same-origin mutations. Scripts that call a deployed API
must also send it, but **Origin is not authentication**: a nonbrowser client can forge
the header. All requests still need the external authentication/network boundary.
Read-only methods and liveness probes remain reachable within that boundary. There
is no anonymous-write or missing-Origin automation exemption. Browser sessions,
logout/revocation and direct-task access denial require later live infrastructure tests.

## Verified PostgreSQL TLS

Deployment validation and runtime TLS setup require a database hostname of at most 253 characters with nonempty labels of up to 63 characters. Labels cannot start or end in a hyphen. Explicit ports must be in the range 1–65535.

The shared database engine factory (including online Alembic migrations) forces
`sslmode=verify-full` and uses the mounted `COPILOT_DB_CA_FILE`. It disables GSS
encryption preference so it cannot substitute for the required TLS connection.
The bundle is parsed before pool creation; missing, relative, unreadable or malformed
bundles fail with a generic configuration error. SQL connection details are not
included in that error or the readiness response.

Explicit weaker `sslmode` values, Unix-socket URLs, multi-host URLs and URL query
overrides for host/hostaddr/service/servicefile are rejected in deployed mode.
The trusted CA setting overrides any `sslrootcert` URL option. Use the actual RDS
DNS endpoint, not a convenient alias that does not match its certificate. This
checkpoint supports a single DNS/IPv4 database host; IPv6 literal configuration is
not supported in deployed mode.

Obtain the selected RDS region's CA bundle through a reviewed distribution step and
mount it read-only, e.g. `/run/certs/rds-ca.pem`. Do not fetch a changing trust bundle
at application startup. The bundle is public certificate material, not a password;
private keys and DB credentials must never be added to images or this repository.
Rotate the mounted bundle with a controlled restart and verify readiness afterward.
No RDS-specific bundle or secret is provisioned by this PR.

`/api/ready` requires verified database connectivity, pgvector and the expected
migration revision. `/api/health` is process liveness and does not prove database
TLS or authentication. Local mode preserves existing database behavior.
[PostgreSQL TLS behavior](https://www.postgresql.org/docs/17/libpq-connect.html)

## Fill the task image slots

Use a trusted template containing FRONTEND_ECR_DIGEST_URI and BACKEND_ECR_DIGEST_URI
as the respective image fields. In Bash run
`python backend/check_task_images.py candidate.json "$ACCOUNT" "$REGION" --render rendered.json < template.json`.
The output file must be new. Other fields are copied unchanged, so keep plaintext
credentials out of the input and review remaining placeholders before registration.

## Check the proposed ECS images

Save verified staging preflight JSON as candidate.json. In Bash run
`python backend/check_task_images.py candidate.json "$ACCOUNT" "$REGION" < task.json`
on the proposed registration input. Only backend and frontend containers using
the corresponding staging ECR digests pass. This offline comparison assumes
a trusted candidate and does not verify image availability or authorize rollout.

## Frontend container modes

Before starting either image, CI checks final environment names and Docker label
keys against the credential denylist. For labels it checks the last dotted segment
and treats hyphens like underscores. This catches names such as
`example.app.aws-secret-access-key`. Arbitrary values and earlier build layers
remain outside the scope of this metadata check.

The same built image supports two fixed upstreams selected at runtime:

| `COPILOT_PROXY_MODE` | Upstream | Use |
| --- | --- | --- |
| Unset or `compose` | `backend:8000` | Existing local Compose network |
| `staging` | `127.0.0.1:8000` | Linux ECS task containing both frontend and backend |

Unknown modes stop the container. There is no arbitrary upstream URL interpolation.
The start script writes generated configuration under `/tmp`, which must be writable
by the unprivileged container user. `frontend/nginx.conf` is now a template consumed
by the image's start script, not a directly loadable standalone nginx configuration.
Origin is forwarded unchanged. Security headers and the React fallback remain.

API proxy buffering/cache are off so event streams are delivered promptly. Connect,
send and read timeouts are 5/30/75 seconds; the backend sends a heartbeat every ten
seconds and the UI reconnects bounded streams. Configure the later ALB idle timeout
to accommodate this heartbeat behavior and test reconnects end to end. Nginx caps
request bodies at 1 MiB and body inactivity at ten seconds; the backend's smaller
per-route and total read-time limits still apply. Request access logs are disabled
here to avoid recording query identifiers; this is not a full observability setup.

## Reproduce validation

CI tests the built backend in staging mode before publication. With no
database URL, even valid-looking Compose fallback settings must fail. With a
synthetic URL and no CA bundle, startup must fail at TLS validation. With the
system CA bundle available, separate containers must still reject disabled TLS,
encryption without hostname verification (`sslmode=require`) and a `hostaddr`
override alongside `verify-full`. Each rejection requires the Uvicorn startup
failure exit code and expected diagnostic within 45 seconds. The positive
control starts with explicit `verify-full`, the same system CA bundle and a
deliberately unavailable loopback database. Liveness must return 200 and readiness
must return the sanitized 503. Missing, null, foreign and duplicate Origin headers
on project creation must return 403. The exact configured Origin must reach
body validation and return 422 for an empty request. This exercises the HTTP
boundary without writing data or establishing a real RDS connection.

The check searches captured logs for a random synthetic credential
and never prints the raw logs. A timeout or unrelated crash fails the check.

To repeat on Linux with Bash, Docker, OpenSSL and GNU timeout, run
`docker build -t copilot-startup-test backend` followed by
`bash scripts/check_staging_startup.sh copilot-startup-test` from the repository
root. The containers have no external network or host mounts. This does not
test live secret injection or prove that every log path is free of secrets.

With the documented development environment installed:

```powershell
cd backend
python -m pytest tests/test_staging_boundaries.py tests/test_database_config.py -q
cd ..
docker build -t copilot-staging-proxy-test frontend
python scripts/smoke_staging_proxy.py --image copilot-staging-proxy-test
```

Backend tests use synthetic certificates and a local PostgreSQL TLS-negotiation
stub to verify accepted CA/hostname combinations and rejection before protocol
startup for untrusted certificates or mismatched hostnames. They also exercise
origin/method failures, bad configuration and TLS downgrade/socket attempts.
The Docker test creates uniquely named disposable containers, forwards to a synthetic
same-task upstream, verifies headers/body limits/streaming/invalid modes and cleans
up its containers. JSON writes must reach the upstream with the original body,
content type and Origin headers intact. The synthetic upstream returns 201 for
the trusted origin and 403 for missing, null, foreign or duplicated origins.
This checks nginx forwarding and response handling. The backend enforces the
actual policy. The test pulls the existing Python base image if unavailable. It does
not connect to AWS, a real database, or a model provider.

For the staging target group, use HTTP GET `/api/ready` on port 8080 with
success code 200. The proxy smoke test drives a synthetic backend through
readiness 200 → 503 → 200 and checks that `/api/health` stays at 200.
It verifies JSON bodies and status codes without following redirects. A static
React fallback, cached success during an outage or rewritten error fails CI.

CI runs backend regressions and the staging proxy smoke test in addition to the
existing Compose-mode container checks. Passing tests do not establish live RDS,
ALB authentication, certificate issuance, or security-group behavior.

The proxy smoke test requires one copy of each configured browser security header on the homepage, API reads and writes, health checks, and event streams. It also checks rejected writes (403), oversized bodies (413), and unavailable storage (503). Review header policy changes alongside the smoke test before deployment.

For staging and production writes, the exact Origin header remains mandatory. If Sec-Fetch-Site is present, the API requires one same-origin value. Clients that omit fetch metadata still pass the origin check with the configured Origin. Preserve these headers through the proxy. This check does not authenticate callers.
