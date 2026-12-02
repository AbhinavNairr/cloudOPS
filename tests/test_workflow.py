"""Workflow and authorization tests. Needs PostgreSQL; the queue and Terraform are faked."""

import os
import subprocess

import psycopg
import pytest
from fastapi.testclient import TestClient

from api import db, queue
from api.app import app
from api.catalog import USERS
from worker import main as worker

if not os.environ.get("DATABASE_URL", "").endswith("_test"):
    pytest.skip("set DATABASE_URL to a throwaway database ending in _test", allow_module_level=True)


def auth(user):
    return (user, USERS[user]["password"])


@pytest.fixture
def jobs(monkeypatch):
    sent = []
    monkeypatch.setattr(queue, "send", sent.append)
    return sent


@pytest.fixture
def client(jobs):
    with db.connect() as conn:
        conn.execute("DROP TABLE IF EXISTS requests, audit")
    with TestClient(app) as c:
        yield c


def submit(client, name="demo-env", template="team-bundle", user="riley"):
    return client.post("/api/requests", json={"name": name, "template": template}, auth=auth(user))


def post(client, path, user):
    return client.post(f"/api/requests/{path}", auth=auth(user))


def get(client, request_id, user="alex"):
    return client.get(f"/api/requests/{request_id}", auth=auth(user)).json()


def test_dev_workspace_is_auto_approved(client, jobs):
    rid = submit(client, template="dev-workspace").json()["id"]
    assert get(client, rid)["status"] == "provisioning"
    assert jobs == [rid]


def test_approval_then_successful_provisioning(client, jobs, monkeypatch):
    rid = submit(client).json()["id"]
    assert jobs == []
    assert post(client, f"{rid}/approve", "avery").status_code == 200
    applied = []
    monkeypatch.setattr(worker, "terraform", lambda *a: applied.append(a) or {"bucket": "b"})
    worker.process(rid)
    worker.process(rid)  # redelivery of a completed job must not re-apply
    row = get(client, rid)
    assert (row["status"], row["resources"], len(applied)) == ("completed", {"bucket": "b"}, 1)
    assert [(a["actor"], a["action"]) for a in row["audit"]] == [
        ("riley", "submit"),
        ("avery", "approve"),
        ("worker", "provision"),
    ]


def test_provisioning_failure_then_admin_retry(client, jobs, monkeypatch):
    rid = submit(client, template="dev-workspace").json()["id"]

    def fail(*a):
        raise subprocess.CalledProcessError(
            1, "terraform", stderr="x\nError: BucketAlreadyExists\n"
        )

    monkeypatch.setattr(worker, "terraform", fail)
    worker.process(rid)
    row = get(client, rid)
    assert (row["status"], row["message"]) == ("failed", "BucketAlreadyExists")
    assert post(client, f"{rid}/retry", "avery").status_code == 403
    assert post(client, f"{rid}/retry", "alex").status_code == 200
    assert jobs == [rid, rid]


def test_rejected_request_is_never_provisioned(client, jobs):
    rid = submit(client).json()["id"]
    assert post(client, f"{rid}/reject", "avery").status_code == 200
    assert post(client, f"{rid}/approve", "avery").status_code == 409
    assert post(client, f"{rid}/retry", "alex").status_code == 409
    assert (get(client, rid)["status"], jobs) == ("rejected", [])


def test_unauthorized_actions_are_blocked_and_audited(client, jobs):
    rid = submit(client).json()["id"]
    assert post(client, f"{rid}/approve", "riley").status_code == 403  # own request
    assert post(client, f"{rid}/approve", "robin").status_code == 403
    own = submit(client, name="admin-env", user="alex").json()["id"]
    assert post(client, f"{own}/approve", "alex").status_code == 403  # no self-approval
    assert client.get(f"/api/requests/{rid}", auth=auth("robin")).status_code == 404
    assert client.get("/api/audit", auth=auth("riley")).status_code == 403
    assert submit(client, name="by-approver", user="avery").status_code == 403
    assert client.get("/api/requests", auth=("riley", "wrong")).status_code == 401
    assert client.get("/api/requests", auth=("nobody", "")).status_code == 401
    log = client.get("/api/audit", auth=auth("alex")).json()
    assert sum(a["outcome"].startswith("denied") for a in log) == 5
    assert jobs == []


@pytest.mark.parametrize("name", ["ab", "Caps", "a;rm -rf", "x-logs", "x-dlq", "trailing-", "a\n"])
def test_invalid_names_are_blocked(client, name):
    assert submit(client, name=name).status_code == 422


def test_invalid_template_extra_field_and_duplicate_name(client):
    assert submit(client, template="../etc").status_code == 422
    body = {"name": "demo-env", "template": "dev-workspace", "hcl": "x"}
    assert client.post("/api/requests", json=body, auth=auth("riley")).status_code == 422
    assert submit(client).status_code == 201
    assert submit(client, user="robin").status_code == 409


def test_queue_outage_changes_nothing(client, monkeypatch):
    rid = submit(client).json()["id"]

    def down(_):
        raise ConnectionError

    monkeypatch.setattr(queue, "send", down)
    assert post(client, f"{rid}/approve", "avery").status_code == 503
    assert get(client, rid)["status"] == "pending_approval"


def test_cross_origin_post_blocked_and_html_pages_render(client):
    form = {"name": "demo-env", "template": "team-bundle"}
    evil = {"Origin": "http://evil.example"}
    assert client.post("/requests", data=form, headers=evil, auth=auth("riley")).status_code == 403
    page = client.post("/requests", data=form, auth=auth("riley"))  # follows the redirect
    assert "pending_approval" in page.text and ">Approve<" not in page.text
    assert ">Approve<" in client.get(page.url.path, auth=auth("avery")).text
    assert "demo-env" in client.get("/", auth=auth("avery")).text


def test_audit_is_append_only(client):
    submit(client)
    with pytest.raises(psycopg.errors.RaiseException), db.connect() as conn:
        conn.execute("DELETE FROM audit")
