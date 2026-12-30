# Staging HTTPS certificate

Supply the approved hostname and authoritative public Route 53 hosted zone ID. Use the same AWS region as the ALB. The validation record must remain in place for renewal. Review existing DNS records before applying. This module creates no application alias.

Pass certificate_arn to the HTTPS listener after validation and public_origin to the backend. Owner approval of the domain is still required.

Standalone child module. Use terraform init -backend=false, terraform validate and terraform test here. Tests use mocked AWS plans. Review inputs and costs before connecting a root stack.
