# Architecture and workflow

```text
Browser ── FastAPI (api/) ── PostgreSQL: requests, audit
              │
              └── SQS (LocalStack) ── worker/ ── Terraform ── LocalStack S3 / SQS
```

## Lifecycle

```text
submit ─┬─ dev-workspace ───────────────► provisioning ─► completed
        └─ team-bundle ─► pending_approval ─┬─ approve ─►      │
                                            └─ reject ─► rejected
                          failed (or stuck provisioning) ─ admin retry ─► provisioning
```

"Draft" is the unsent form and is not stored. "Submitted" is the `submit` audit record.

## Catalog

| Template | Creates | Approval |
|---|---|---|
| dev-workspace | 1 S3 bucket, 1 SQS queue | automatic |
| team-bundle | 2 S3 buckets, 1 SQS queue, 1 dead-letter queue | required |

The only inputs are the template key and a name (3-32 of `a-z 0-9 -`, starting with a letter,
not ending in `-logs` or `-dlq`). No user-supplied Terraform or shell text is ever run.

## Operational controls

- Every state change writes an audit row (actor, action, time, request ID, outcome) in the
  same transaction. Denied actions by signed-in users are recorded too; failed logins and
  schema-level rejections (for example an extra JSON field) are not.
- A job is enqueued before the state change commits. If the queue is down, nothing changes.
- Re-delivered jobs for finished requests are ignored. Each environment has its own Terraform
  state, so retrying an apply does not duplicate resources.
- Cross-origin POSTs are rejected.
- The UI shows a short error line; full Terraform output stays in worker logs.
