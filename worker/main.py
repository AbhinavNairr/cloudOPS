import json
import logging
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from api import db, queue
from api.catalog import NAME_PATTERN, TEMPLATES

log = logging.getLogger("worker")
TERRAFORM_SRC = Path(__file__).parent.parent / "terraform"


def terraform(template, name):
    """Apply a predefined template and return its outputs."""
    # One directory (and local state file) per environment makes re-apply idempotent.
    workdir = Path(os.environ.get("STATE_DIR", "/state")) / name
    workdir.mkdir(parents=True, exist_ok=True)
    shutil.copy(TERRAFORM_SRC / template / "main.tf", workdir)
    env = {**os.environ, "TF_VAR_name": name, "TF_IN_AUTOMATION": "1"}

    def run(*args):
        return subprocess.run(
            ["terraform", f"-chdir={workdir}", *args, "-no-color"],
            env=env, check=True, capture_output=True, text=True, timeout=120,
        ).stdout  # fmt: skip

    run("init", "-input=false")
    log.info(run("apply", "-input=false", "-auto-approve"))
    return {k: v["value"] for k, v in json.loads(run("output", "-json")).items()}


def error_summary(exc):
    """Short message for the UI. Full output goes to the worker log only."""
    if isinstance(exc, subprocess.TimeoutExpired):
        return "terraform timed out; check LocalStack health"
    if isinstance(exc, subprocess.CalledProcessError):
        log.error(exc.stderr)
        match = re.search(r"Error: (.+)", exc.stderr or "")
        return match.group(1)[:300] if match else "terraform failed; see worker logs"
    return f"{type(exc).__name__}; see worker logs"


def process(request_id):
    with db.connect() as conn:
        # FOR UPDATE waits for the API transaction that enqueued this job to commit
        row = conn.execute(
            "SELECT * FROM requests WHERE id=%s FOR UPDATE", (request_id,)
        ).fetchone()
    if not row or row["status"] != "provisioning":
        log.info("request %s: nothing to do", request_id)  # duplicate or stale delivery
        return
    message, resources = "", {}
    try:
        if row["template"] not in TEMPLATES or not re.fullmatch(NAME_PATTERN, row["name"]):
            raise ValueError("request does not match the catalog")
        resources = terraform(row["template"], row["name"])
        status = "completed"
    except Exception as exc:
        log.exception("request %s failed", request_id)
        status, message = "failed", error_summary(exc)
    with db.connect() as conn:
        conn.execute(
            "UPDATE requests SET status=%s, message=%s, resources=%s WHERE id=%s",
            (status, message, json.dumps(resources), request_id),
        )
        db.audit(conn, "worker", "provision", request_id, status)
    log.info("request %s: %s", request_id, status)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    db.init()
    sqs = queue.client()
    # shortcut: one worker, one job at a time; add per-request locking before scaling out
    while True:
        try:
            url = queue.url(sqs)
            reply = sqs.receive_message(QueueUrl=url, WaitTimeSeconds=10, MaxNumberOfMessages=1)
            for msg in reply.get("Messages", []):
                process(int(msg["Body"]))
                sqs.delete_message(QueueUrl=url, ReceiptHandle=msg["ReceiptHandle"])
        except Exception:
            log.exception("worker loop error; retrying")
            time.sleep(3)


if __name__ == "__main__":
    main()
