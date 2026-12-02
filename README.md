# OpsKit: Self-Service Environment Provisioner

A **local cloud-operations simulation**: request a predefined environment, get it approved,
provision it with Terraform against floci (a local AWS emulator), and review who did what. No real cloud account.

## Run

Prerequisites: Docker with Compose v2.

```sh
docker compose up --build -d --wait   # start, then open http://127.0.0.1:8000
docker compose down                   # stop (keeps the database and Terraform state)
docker compose down -v                # stop and erase everything
```

Set `OPSKIT_PORT` if 8000 is taken. floci and PostgreSQL are not published on the host.

## Sample accounts (fictional, dummy passwords)

| User | Password | Role | Can |
|---|---|---|---|
| riley, robin | demo-riley, demo-robin | requester | submit; see own requests |
| avery | demo-avery | approver | see all; approve or reject |
| alex | demo-alex | admin | all of the above, retry, `GET /api/audit` |

Nobody can approve or reject their own request. The browser remembers the login, so use a
separate private window for each account.

## Documentation

- [Architecture and workflow](docs/architecture.md)
- [Demo script](docs/demo.md)
- [Runbook: failed provisioning](docs/runbook.md)

## Tests

```sh
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt

# workflow and authorization tests: need a throwaway PostgreSQL (name must end in _test)
docker run -d --rm --name opskit-testdb -e POSTGRES_PASSWORD=dummy -e POSTGRES_DB=opskit_test \
  -p 127.0.0.1:55432:5432 postgres:17-alpine
DATABASE_URL=postgresql://postgres:dummy@127.0.0.1:55432/opskit_test pytest tests/test_workflow.py
docker stop opskit-testdb

# live end-to-end tests: need the stack running
OPSKIT_URL=http://127.0.0.1:8000 pytest tests/test_integration.py
```

## Measured locally

One 20-thread Linux machine, Docker 29, floci 2.6.0, one worker, no concurrent load, 2026-12-02.

| Measure | Result |
|---|---|
| Templates | 2 |
| Workflow and authorization tests | 16 passed |
| Live end-to-end tests | 3 passed (2 provisioning, 1 forced failure) |
| Timed runs recorded, all completed | 8 (3 dev-workspace, 5 team-bundle) |
| Approval to completed, dev-workspace | 41.6 to 42.0 s |
| Approval to completed, team-bundle | 66.5 to 87.2 s |

Each SQS queue takes about 25 s because the AWS Terraform provider waits for attributes to
settle. These are simulator results, not evidence of production performance.
The GitHub Actions workflow (lint, tests, Terraform validation, end-to-end) passed on GitHub.

## Limitations

- Role-based access control in a local simulator: HTTP Basic over plain HTTP, hardcoded
  users, no sessions, logout or rate limiting. Not SSO or production IAM.
- floci runs with in-memory storage and does not keep resources across restarts. Requests still show `completed`
  afterwards; there is no drift detection.
- One worker, one job at a time.
- No environment deletion or update. Names are never reused, including rejected ones.
- A failed apply can leave some resources created; retrying finishes them.
- Audit rows are append-only via a database trigger, which the database owner can remove.
- No schema migrations. After a schema change, reset with `docker compose down -v`.
