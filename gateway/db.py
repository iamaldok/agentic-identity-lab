"""PostgreSQL access for the gateway. Only the gateway connects to this database."""
import os
import time

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb  # noqa: F401  (re-exported for the other modules)
from psycopg_pool import ConnectionPool

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    task_id  text PRIMARY KEY,
    budget   integer NOT NULL,
    spent    integer NOT NULL DEFAULT 0,
    reserved integer NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS operations (
    operation_id text PRIMARY KEY,
    task_id      text NOT NULL,
    service      text NOT NULL,
    action_hash  text NOT NULL,
    cost         integer NOT NULL,
    state        text NOT NULL,        -- reserved | confirmed | not_performed | unknown
    result       jsonb
);
CREATE TABLE IF NOT EXISTS approvals (
    approval_id text PRIMARY KEY,
    task_id     text NOT NULL,
    action      jsonb NOT NULL,        -- the canonical action shown to the approver
    action_hash text NOT NULL,
    status      text NOT NULL,         -- pending | approved
    approver    text,
    expires_at  double precision,
    used_by     text                   -- operation id that consumed the approval
);
CREATE TABLE IF NOT EXISTS facts (
    key   text PRIMARY KEY,
    value jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence (
    id     bigserial PRIMARY KEY,
    record jsonb NOT NULL
);
"""

pool: ConnectionPool | None = None


def connect():
    global pool
    for _ in range(60):   # the database container may still be starting
        try:
            psycopg.connect(os.environ["DATABASE_URL"]).close()
            break
        except psycopg.OperationalError:
            time.sleep(1)
    pool = ConnectionPool(
        os.environ["DATABASE_URL"],
        min_size=4,
        max_size=20,
        kwargs={"row_factory": dict_row, "autocommit": True},
    )
    execute(SCHEMA)


def execute(sql: str, params=None):
    with pool.connection() as conn:
        conn.execute(sql, params)


def one(sql: str, params=None) -> dict | None:
    with pool.connection() as conn:
        return conn.execute(sql, params).fetchone()


def many(sql: str, params=None) -> list[dict]:
    with pool.connection() as conn:
        return conn.execute(sql, params).fetchall()


def reset():
    execute("TRUNCATE tasks, operations, approvals, facts, evidence RESTART IDENTITY")
