mock_provider "aws" {
  override_during = plan
}
variables {
  availability_zones = ["us-east-1a", "us-east-1b"]
  cidr               = "10.42.0.0/16"
}
run "separate_networks" {
  command = plan
  assert {
    condition     = length(distinct(concat(aws_subnet.public[*].cidr_block, aws_subnet.database[*].cidr_block))) == 4 && alltrue([for s in aws_subnet.database : !s.map_public_ip_on_launch]) && one(aws_route_table.public.route).cidr_block == "0.0.0.0/0"
    error_message = "Require disjoint subnets and an Internet route for public traffic."
  }
}
run "reject_one_zone" {
  command = plan
  variables { availability_zones = ["us-east-1a", "us-east-1a"] }
  expect_failures = [var.availability_zones]
}
run "reject_public_range" {
  command = plan
  variables { cidr = "192.0.2.0/24" }
  expect_failures = [var.cidr]
}