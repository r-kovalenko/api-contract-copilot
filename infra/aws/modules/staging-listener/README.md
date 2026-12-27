# Staging HTTPS listener

Supply the ALB, ACM certificate and target group ARNs plus the dedicated owner-only Cognito pool ARN, domain and app client ID. The client needs a secret, authorization code flow, openid scope and the exact https://HOST/oauth2/idpresponse callback. No client secret is passed here.

Restrict ALB ingress to the owner CIDR. Default actions cover the UI and API. Do not add bypass rules or other forwarding listeners. Verify unauthenticated requests and session expiry before staging access.

Standalone child module. Run `terraform init -backend=false`, `terraform validate` and `terraform test` here. Tests use mocked AWS plans. Review inputs and costs before connecting to a root stack.
