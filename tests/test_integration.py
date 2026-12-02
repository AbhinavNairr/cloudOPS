"""Real stack: API -> SQS -> worker -> Terraform -> floci. Needs `docker compose up`."""

import os
import subprocess
import time
import uuid

import httpx
import pytest

URL = os.environ.get("OPSKIT_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set OPSKIT_URL to run against the live stack")

RILEY, AVERY = ("riley", "demo-riley"), ("avery", "demo-avery")


def floci(*args):
    cmd = ["docker", "compose", "exec", "-T", "floci", "awslocal", *args]
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def submit(name, template):
    body = {"name": name, "template": template}
    reply = httpx.post(f"{URL}/api/requests", json=body, auth=RILEY)
    reply.raise_for_status()
    return reply.json()["id"]


def finished(request_id):
    for _ in range(120):
        row = httpx.get(f"{URL}/api/requests/{request_id}", auth=AVERY).json()
        if row["status"] in ("completed", "failed"):
            return row
        time.sleep(1)
    pytest.fail(f"request {request_id} still {row['status']}")


@pytest.mark.parametrize("template", ["dev-workspace", "team-bundle"])
def test_provisions_real_resources(template):
    name = f"it-{uuid.uuid4().hex[:8]}"
    rid = submit(name, template)
    if template == "team-bundle":
        httpx.post(f"{URL}/api/requests/{rid}/approve", auth=AVERY).raise_for_status()
    row = finished(rid)
    assert row["status"] == "completed", row["message"]
    assert f"opskit-{name}" in floci("s3", "ls")
    assert f"opskit-{name}" in floci("sqs", "list-queues")


def test_conflicting_queue_fails_visibly():
    name = f"it-{uuid.uuid4().hex[:8]}"
    queue = ["--queue-name", f"opskit-{name}", "--attributes", "VisibilityTimeout=999"]
    floci("sqs", "create-queue", *queue)
    row = finished(submit(name, "dev-workspace"))
    assert row["status"] == "failed"
    assert "QueueAlreadyExists" in row["message"]
