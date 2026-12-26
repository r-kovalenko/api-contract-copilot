# Credentials and GitHub environments

Use separate `staging` and `production` environments in each repository. Only `main` is allowed, and a required owner review gates jobs referencing that environment. Self-review is allowed for this one-person project so it does not deadlock. When another maintainer joins, require independent review. Environment protection is not hosting: no server or paid resource is provisioned.

The staging scan workflow requires all three temporary role outputs before invoking the scan client. Missing credentials stop the step before report creation. Check the role assumption step and keep long-lived keys out of the workflow.

## Store values directly in GitHub

Open repository **Settings â†’ Environments â†’ staging (or production) â†’ Environment secrets â†’ Add environment secret**. Never paste credentials into issues, PRs, Markdown, workflow YAML, or chat.

In the main Copilot repository, prepare these names:

| Name | GitHub storage | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | Environment secret | Backend database connection string, including its password |
| `OPENAI_API_KEY` | Environment secret | Required only when the selected provider is OpenAI |
| `LLM_PROVIDER` | Environment variable | Defaults to `fake`. Set `openai` only for approved live use |
| `LLM_ENABLE_LIVE` | Environment variable | Defaults to `0` for fake. OpenAI requires `1` |
| `OPENAI_MODEL` | Environment variable | Required only for OpenAI |
| `APP_ENV` | Environment variable | Must match the selected `staging` or `production` environment |
| `COPILOT_PUBLIC_ORIGIN` | Environment variable | Canonical HTTPS origin without a trailing slash |
| `COPILOT_DB_CA_FILE` | Environment variable | Absolute Linux path to the reviewed CA bundle inside the task |

Only add the provider key you use. Demo repositories use synthetic fixtures and need no model or database credentials. Do not copy production keys into demos.

CLI alternative: run these locally; `gh secret set` prompts for the value without putting it in the command itself:

```sh
gh secret set DATABASE_URL --repo r-kovalenko/api-contract-copilot --env staging
gh variable set APP_ENV --body staging --repo r-kovalenko/api-contract-copilot --env staging
gh variable set COPILOT_PUBLIC_ORIGIN --repo r-kovalenko/api-contract-copilot --env staging
gh variable set COPILOT_DB_CA_FILE --repo r-kovalenko/api-contract-copilot --env staging
```

Repeat for `production` with different credentials. No placeholder or real secret values are created by repository setup. GitHub will not return secret values after they are saved.

## Runtime use

For staged backend processes, configure `APP_ENV`, `COPILOT_PUBLIC_ORIGIN` and
`COPILOT_DB_CA_FILE` as described in [staging safeguards](staging-application.md).
These are nonsecret settings; the CA path must refer to a mounted, reviewed public
CA bundle. Database passwords stay in runtime secrets. Online migrations use the
same TLS safeguards. Local Compose keeps its existing local configuration.

The [AWS foundation](aws-foundation.md) prepares an OIDC image-publishing role
scoped to this repository's protected `staging` environment and two ECR repositories.
The separate scan review role uses the same staging trust and only grants
[`ecr:DescribeImageScanFindings`](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ecr.html)
on those two repositories. After provisioning, use the `scan_review_role_arn`
output as the protected staging variable `AWS_SCAN_REVIEW_ROLE_ARN`. Use this
role for review jobs without publishing credentials. Both roles trust the same
environment, so review workflow changes and restrict staging access to main.
Role ARNs and AWS region are future environment variables. No live AWS
workflow is enabled yet. AWS runtime secrets will use Secrets Manager; the
foundation does not copy existing GitHub secrets or create secret values.

In Actions, run **Check environment configuration** from `main`, select the protected environment and complete its required review. The check reports only invalid setting names. Correct them in that environment and rerun. The default fake provider needs no API key. The workflow passes the OpenAI key only for an explicit OpenAI live configuration. Anthropic is unsupported.

The check validates the target, origin, CA path format and provider settings.
It checks PostgreSQL URL syntax, required credentials, hostname, optional port
and database name offline. Percent-encode special characters in credentials.
Omit `sslmode` for the runtime default or supply `verify-full` once. Connection
overrides such as `host`, `service` and `password` in the query are rejected.
Only backend startup and readiness can check the mounted CA and live connection.
The workflow never connects to a database, calls a model or deploys anything.
Ordinary CI uses synthetic values.

In a future deployment job, bind `environment: staging` or `environment: production`, inject `${{ secrets.NAME }}` into only the step that needs it, and pass it to the hosting provider's server-side secret store. Prefer OIDC for cloud authentication instead of a persistent cloud access key. Configure the trust policy for the exact repository and environment once the host is chosen.

GitHub environment secrets do not automatically become a local `.env`, a container's runtime environment, or a deployed application's configuration. The deployment integration must explicitly deliver them. Never put secrets in Docker `ARG`/`ENV` build layers, frontend `VITE_*` variables, command traces, or uploaded artifacts. Do not generate a `.env` artifact in CI.

## Local development and rotation

Copy `.env.example` to `.env`, set a unique local `POSTGRES_PASSWORD`, and keep the populated file ignored. Environment files are local plaintext configuration, not encrypted storage. Compose passes database values to the backend, which builds a properly escaped PostgreSQL URL; an explicit `DATABASE_URL` overrides those values. Outside Compose, export `DATABASE_URL` in the backend process environment; Python does not automatically load `.env`. The [provider boundary](model-providers.md) supports explicit server-side live opt-in; Compose does not yet forward provider configuration. Keep separate credentials for every environment with the minimum permissions and provider budget needed.

If a credential leaks, revoke/rotate it at the provider, update GitHub and the runtime secret store, and review usage. Removing the current file or masking logs does not revoke the credential or erase Git history. GitHub push protection and Gitleaks reduce accidental exposure; neither replaces rotation.

References: [GitHub environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments), [OWASP Secrets Management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html).

The manual environment check runs only from main in r-kovalenko/api-contract-copilot. Forks and other refs skip validation. A skipped job provides no deployment evidence.

For the offline-model ECS task, run `python backend/check_task_secrets.py "$DATABASE_SECRET_ARN" < task.json` in Bash with the independently approved Secrets Manager ARN. Only the backend may reference DATABASE_URL. Environment files and extra secret mappings fail review. Name checks cannot detect arbitrary secret values or validate IAM access.
