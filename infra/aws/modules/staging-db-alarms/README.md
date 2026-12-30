# Staging database pressure alerts

Supply the RDS instance identifier and a confirmed SNS topic permitting CloudWatch publications. The initial thresholds assume the proposed 20 GiB database. Check minimum free storage at or below 4 GiB and average CPU at or above 85 percent for two consecutive five-minute periods. Missing data remains distinct from recovery. Review thresholds after measuring the workload.

Verify notification delivery in the recovery drill. No scaling or failover action is attached.

Standalone child module. Use terraform init -backend=false, terraform validate and terraform test here. Tests use mocked AWS plans. Review inputs and costs before connecting a root stack.
