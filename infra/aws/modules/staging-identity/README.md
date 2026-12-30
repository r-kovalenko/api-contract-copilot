# Staging owner identity

Use the dedicated pool for the single approved operator. Self-registration is disabled. Administrators can still create multiple accounts, so restrict provisioning permissions and verify only the owner exists before opening the listener. Enroll TOTP at first login. Recovery requires an administrator.

Supply the domain and authorization-code app client separately. Keep passwords, app client secrets and enrollment material outside this module. Deletion protection must be deliberately disabled before teardown.

Standalone child module. Run `terraform init -backend=false`, `terraform validate` and `terraform test` here. Tests use mocked AWS plans. Review inputs and costs before connecting to a root stack.
