# Credentials and GitHub environments

Use separate `staging` and `production` environments in each repository. Only `main` is allowed, and a required owner review gates jobs referencing that environment. Self-review is allowed for this one-person project so it does not deadlock. When another maintainer joins, require independent review. Environment protection is not hosting: no server or paid resource is provisioned.

## Store values directly in GitHub

Open repository **Settings â†’ Environments â†’ staging (or production) â†’ Environment secrets â†’ Add environment secret**. Never paste credentials into issues, PRs, Markdown, workflow YAML, or chat.

In the main Copilot repository, prepare these names:

| Name | GitHub storage | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | Environment secret | Backend database connection string, including its password |
| `OPENAI_API_KEY` | Environment secret | Required only when the selected provider is OpenAI |
| `ANTHROPIC_API_KEY` | Environment secret | Required only when the selected provider is Anthropic |
| `LLM_PROVIDER` | Environment variable | `openai` or `anthropic`; defaults to `openai` |
| `APP_ENV` | Environment variable | `staging` or `production` |

Only add the provider key you use. Demo repositories use synthetic fixtures and need no model or database credentials. Do not copy production keys into demos.

CLI alternative: run these locally; `gh secret set` prompts for the value without putting it in the command itself:

```sh
gh secret set DATABASE_URL --repo r-kovalenko/api-contract-copilot --env staging
gh secret set OPENAI_API_KEY --repo r-kovalenko/api-contract-copilot --env staging
gh variable set LLM_PROVIDER --body openai --repo r-kovalenko/api-contract-copilot --env staging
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
Its ARN and AWS region are future environment variables, not secrets. No live AWS
workflow is enabled yet. AWS runtime secrets will use Secrets Manager; the
foundation does not copy existing GitHub secrets or create secret values.

In the main Copilot repository, the manual **Check environment configuration** workflow runs only from `main`, requires the selected environment review, and checks that required names are nonempty. It never prints values, connects to a database, calls a model, or deploys anything. Its presence check does not prove credentials are valid. Ordinary CI never receives these secrets.

In a future deployment job, bind `environment: staging` or `environment: production`, inject `${{ secrets.NAME }}` into only the step that needs it, and pass it to the hosting provider's server-side secret store. Prefer OIDC for cloud authentication instead of a persistent cloud access key. Configure the trust policy for the exact repository and environment once the host is chosen.

GitHub environment secrets do not automatically become a local `.env`, a container's runtime environment, or a deployed application's configuration. The deployment integration must explicitly deliver them. Never put secrets in Docker `ARG`/`ENV` build layers, frontend `VITE_*` variables, command traces, or uploaded artifacts. Do not generate a `.env` artifact in CI.

## Local development and rotation

Copy `.env.example` to `.env`, set a unique local `POSTGRES_PASSWORD`, and keep the populated file ignored. Environment files are local plaintext configuration, not encrypted storage. Compose passes database values to the backend, which builds a properly escaped PostgreSQL URL; an explicit `DATABASE_URL` overrides those values. Outside Compose, export `DATABASE_URL` in the backend process environment; Python does not automatically load `.env`. The [provider boundary](model-providers.md) supports explicit server-side live opt-in; Compose does not yet forward provider configuration. Keep separate credentials for every environment with the minimum permissions and provider budget needed.

If a credential leaks, revoke/rotate it at the provider, update GitHub and the runtime secret store, and review usage. Removing the current file or masking logs does not revoke the credential or erase Git history. GitHub push protection and Gitleaks reduce accidental exposure; neither replaces rotation.

References: [GitHub environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments), [OWASP Secrets Management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html).
