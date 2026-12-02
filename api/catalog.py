# The whole service catalog. Each key matches a directory under terraform/.
TEMPLATES = {
    "dev-workspace": {
        "description": "1 S3 bucket + 1 SQS queue",
        "needs_approval": False,
    },
    "team-bundle": {
        "description": "2 S3 buckets + 1 SQS queue with dead-letter queue",
        "needs_approval": True,
    },
}

# Only user input that reaches Terraform.
# -logs and -dlq are suffixes team-bundle appends; allowing them would let two requests collide.
NAME_PATTERN = r"(?!.*-(logs|dlq)$)[a-z][a-z0-9-]{2,30}[a-z0-9]"

# Fictional accounts with dummy passwords, for the local simulator only.
USERS = {
    "riley": {"password": "demo-riley", "role": "requester"},
    "robin": {"password": "demo-robin", "role": "requester"},
    "avery": {"password": "demo-avery", "role": "approver"},
    "alex": {"password": "demo-alex", "role": "admin"},
}
