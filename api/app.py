import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from api import db, queue
from api.catalog import NAME_PATTERN, TEMPLATES, USERS


@asynccontextmanager
async def lifespan(app):
    db.init()
    yield


app = FastAPI(title="OpsKit (local simulation)", lifespan=lifespan)
pages = Jinja2Templates(directory=Path(__file__).parent / "templates")
basic = HTTPBasic()


@app.middleware("http")
async def block_cross_site_posts(request: Request, call_next):
    # Browsers resend Basic credentials automatically, so other sites could forge POSTs.
    origin = request.headers.get("origin")
    if request.method == "POST" and origin:
        if urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "cross-origin request blocked"}, status_code=403)
    return await call_next(request)


def current_user(creds: HTTPBasicCredentials = Depends(basic)):
    user = USERS.get(creds.username)
    expected = user["password"] if user else ""
    if not secrets.compare_digest(creds.password.encode(), expected.encode()) or not user:
        raise HTTPException(401, "bad credentials", headers={"WWW-Authenticate": "Basic"})
    return {"name": creds.username, "role": user["role"]}


def deny(user, action, request_id, reason, status=403):
    with db.connect() as conn:  # own transaction, so the record survives the raise
        db.audit(conn, user["name"], action, request_id, f"denied: {reason}")
    raise HTTPException(status, reason)


def require_role(user, action, request_id, *roles):
    if user["role"] not in roles:
        deny(user, action, request_id, f"requires role {' or '.join(roles)}")


def load(conn, user, request_id):
    row = conn.execute("SELECT * FROM requests WHERE id=%s", (request_id,)).fetchone()
    # requesters get 404 for other people's requests, so ids reveal nothing
    if not row or (user["role"] == "requester" and row["requester"] != user["name"]):
        raise HTTPException(404, "no such request")
    return row


def enqueue(request_id):
    # Called inside the DB transaction: if the queue is down, the state change rolls back.
    try:
        queue.send(request_id)
    except Exception:
        raise HTTPException(503, "job queue unavailable; nothing was changed")


def submit(user, template, name):
    require_role(user, "submit", None, "requester", "admin")
    if template not in TEMPLATES:
        deny(user, "submit", None, "unknown template", 422)
    if not re.fullmatch(NAME_PATTERN, name):
        deny(user, "submit", None, "invalid name", 422)
    needs_approval = TEMPLATES[template]["needs_approval"]
    status = "pending_approval" if needs_approval else "provisioning"
    try:
        with db.connect() as conn:
            request_id = conn.execute(
                "INSERT INTO requests (name, template, requester, status)"
                " VALUES (%s,%s,%s,%s) RETURNING id",
                (name, template, user["name"], status),
            ).fetchone()["id"]
            db.audit(conn, user["name"], "submit", request_id, status)
            if not needs_approval:
                db.audit(conn, "system", "auto-approve", request_id, "provisioning")
                enqueue(request_id)
    except psycopg.errors.UniqueViolation:
        deny(user, "submit", None, "name already in use", 409)
    return request_id


def decide(user, request_id, action):
    require_role(user, action, request_id, "approver", "admin")
    with db.connect() as conn:
        row = load(conn, user, request_id)
    if row["requester"] == user["name"]:
        deny(user, action, request_id, "cannot decide your own request")
    status = "provisioning" if action == "approve" else "rejected"
    transition(user, request_id, action, ["pending_approval"], status)


def retry(user, request_id):
    require_role(user, "retry", request_id, "admin")
    with db.connect() as conn:
        load(conn, user, request_id)
    # 'provisioning' is retryable too: a LocalStack restart drops queued jobs
    transition(user, request_id, "retry", ["failed", "provisioning"], "provisioning")


def transition(user, request_id, action, from_statuses, to_status):
    with db.connect() as conn:
        changed = conn.execute(
            "UPDATE requests SET status=%s, message='' WHERE id=%s AND status = ANY(%s)",
            (to_status, request_id, from_statuses),
        ).rowcount
        if changed:
            db.audit(conn, user["name"], action, request_id, to_status)
            if to_status == "provisioning":
                enqueue(request_id)
    if not changed:
        deny(user, action, request_id, "not allowed in the current status", 409)


def list_requests(user):
    with db.connect() as conn:
        if user["role"] == "requester":
            return conn.execute(
                "SELECT * FROM requests WHERE requester=%s ORDER BY id DESC", (user["name"],)
            ).fetchall()
        return conn.execute("SELECT * FROM requests ORDER BY id DESC").fetchall()


def detail(user, request_id):
    with db.connect() as conn:
        row = load(conn, user, request_id)
        history = conn.execute(
            "SELECT * FROM audit WHERE request_id=%s ORDER BY id", (request_id,)
        ).fetchall()
    return row, history


# --- JSON API ---


class NewRequest(BaseModel, extra="forbid"):
    template: str
    name: str


@app.post("/api/requests", status_code=201)
def api_submit(body: NewRequest, user=Depends(current_user)):
    return {"id": submit(user, body.template, body.name)}


@app.get("/api/requests")
def api_list(user=Depends(current_user)):
    return list_requests(user)


@app.get("/api/requests/{request_id}")
def api_detail(request_id: int, user=Depends(current_user)):
    row, history = detail(user, request_id)
    return {**row, "audit": history}


@app.post("/api/requests/{request_id}/approve")
def api_approve(request_id: int, user=Depends(current_user)):
    decide(user, request_id, "approve")
    return {"ok": True}


@app.post("/api/requests/{request_id}/reject")
def api_reject(request_id: int, user=Depends(current_user)):
    decide(user, request_id, "reject")
    return {"ok": True}


@app.post("/api/requests/{request_id}/retry")
def api_retry(request_id: int, user=Depends(current_user)):
    retry(user, request_id)
    return {"ok": True}


@app.get("/api/audit")
def api_audit(user=Depends(current_user)):
    require_role(user, "view-audit", None, "admin")
    with db.connect() as conn:
        return conn.execute("SELECT * FROM audit ORDER BY id").fetchall()


@app.get("/health")
def health():
    with db.connect() as conn:
        conn.execute("SELECT 1")
    return {"ok": True}


# --- HTML pages (same functions as the API) ---


@app.get("/")
def home(request: Request, user=Depends(current_user)):
    context = {"user": user, "requests": list_requests(user), "templates": TEMPLATES}
    return pages.TemplateResponse(request, "index.html", {**context, "pattern": NAME_PATTERN})


@app.get("/requests/{request_id}")
def show(request: Request, request_id: int, user=Depends(current_user)):
    row, history = detail(user, request_id)
    context = {"user": user, "r": row, "history": history}
    return pages.TemplateResponse(request, "detail.html", context)


@app.post("/requests")
def form_submit(template: str = Form(), name: str = Form(), user=Depends(current_user)):
    return RedirectResponse(f"/requests/{submit(user, template, name)}", status_code=303)


@app.post("/requests/{request_id}/{action}")
def form_action(request_id: int, action: str, user=Depends(current_user)):
    if action in ("approve", "reject"):
        decide(user, request_id, action)
    elif action == "retry":
        retry(user, request_id)
    else:
        raise HTTPException(404)
    return RedirectResponse(f"/requests/{request_id}", status_code=303)
