terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}
variable "availability_zones" {
  type = list(string)
  validation {
    condition     = length(distinct(var.availability_zones)) == 2 && length(var.availability_zones) == 2
    error_message = "Provide two distinct availability zones in the chosen region."
  }
}
variable "cidr" {
  type = string
  validation {
    condition     = can(cidrnetmask(var.cidr)) && can(regex("^10[.][0-9]{1,3}[.]0[.]0/16$", var.cidr))
    error_message = "Choose a non-overlapping 10.x.0.0/16 network."
  }
}
resource "aws_vpc" "app" {
  cidr_block           = var.cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
}
resource "aws_internet_gateway" "app" { vpc_id = aws_vpc.app.id }
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.app.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.app.id
  }
}
resource "aws_route_table" "database" { vpc_id = aws_vpc.app.id }
resource "aws_subnet" "public" {
  count                   = 2
  vpc_id                  = aws_vpc.app.id
  availability_zone       = var.availability_zones[count.index]
  cidr_block              = cidrsubnet(var.cidr, 8, count.index)
  map_public_ip_on_launch = false
}
resource "aws_subnet" "database" {
  count                   = 2
  vpc_id                  = aws_vpc.app.id
  availability_zone       = var.availability_zones[count.index]
  cidr_block              = cidrsubnet(var.cidr, 8, count.index + 2)
  map_public_ip_on_launch = false
}
resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}
resource "aws_route_table_association" "database" {
  count          = 2
  subnet_id      = aws_subnet.database[count.index].id
  route_table_id = aws_route_table.database.id
}
output "vpc_id" { value = aws_vpc.app.id }
output "public_subnets" { value = aws_subnet.public[*].id }
output "private_subnet_ids" { value = aws_subnet.database[*].id }
