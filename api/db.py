import os

import psycopg
from psycopg.rows import dict_row

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id          serial PRIMARY KEY,
    name        text NOT NULL UNIQUE,  -- names the cloud resources, so never shared
    template    text NOT NULL,
    requester   text NOT NULL,
    status      text NOT NULL CHECK (status IN
                ('pending_approval','provisioning','completed','failed','rejected')),
    message     text NOT NULL DEFAULT '',
    resources   jsonb NOT NULL DEFAULT '{}',
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS audit (
    id          serial PRIMARY KEY,
    at          timestamptz NOT NULL DEFAULT now(),
    actor       text NOT NULL,
    action      text NOT NULL,
    request_id  integer,  -- no FK: denied attempts may name a request that does not exist
    outcome     text NOT NULL
);
CREATE OR REPLACE FUNCTION audit_is_append_only() RETURNS trigger LANGUAGE plpgsql AS
$$ BEGIN RAISE EXCEPTION 'audit records are append-only'; END $$;
CREATE OR REPLACE TRIGGER audit_append_only BEFORE UPDATE OR DELETE ON audit
    FOR EACH ROW EXECUTE FUNCTION audit_is_append_only();
"""


def connect():
    """Use as a context manager: commits on success, rolls back on exception."""
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)


def init():
    with connect() as conn:
        # api and worker both start at once; serialize schema creation
        conn.execute("SELECT pg_advisory_xact_lock(1)")
        conn.execute(SCHEMA)


def audit(conn, actor, action, request_id, outcome):
    conn.execute(
        "INSERT INTO audit (actor, action, request_id, outcome) VALUES (%s,%s,%s,%s)",
        (actor, action, request_id, outcome),
    )
