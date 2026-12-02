terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "5.100.0"
    }
  }
}

# LocalStack only: dummy credentials and a fixed local endpoint.
provider "aws" {
  region                      = "us-east-1"
  access_key                  = "test"
  secret_key                  = "test"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
  s3_use_path_style           = true

  endpoints {
    s3  = "http://localstack:4566"
    sqs = "http://localstack:4566"
  }
}

variable "name" {
  type = string
}

resource "aws_s3_bucket" "data" {
  bucket = "opskit-${var.name}"
}

resource "aws_s3_bucket" "logs" {
  bucket = "opskit-${var.name}-logs"
}

resource "aws_sqs_queue" "dead_letter" {
  name = "opskit-${var.name}-dlq"
}

resource "aws_sqs_queue" "jobs" {
  name = "opskit-${var.name}"
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dead_letter.arn
    maxReceiveCount     = 5
  })
}

output "bucket" {
  value = aws_s3_bucket.data.bucket
}

output "logs_bucket" {
  value = aws_s3_bucket.logs.bucket
}

output "queue_url" {
  value = aws_sqs_queue.jobs.url
}

output "dead_letter_queue_url" {
  value = aws_sqs_queue.dead_letter.url
}
