#!/usr/bin/env bash
# Run from infra/aws on a clean CI checkout.
set -euo pipefail
shopt -s nullglob
for module in modules/staging-*/; do
  (
    cd "$module"
    tests=(tests/*.tftest.hcl)
    if [[ ! -f main.tf || ${#tests[@]} == 0 ]]; then
      echo "Missing module or tests in $module" >&2
      exit 1
    fi
    terraform fmt -check -recursive
    cp -n ../../foundation/.terraform.lock.hcl .terraform.lock.hcl
    terraform init -input=false -backend=false -lockfile=readonly
    terraform validate
    terraform test
  )
done
