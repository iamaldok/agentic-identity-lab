"""Evidence log. Written by the gateway, never by the agent.

Every field comes from what the gateway verified or did itself: the verified
credential, the exact request, the policy answer, the facts it consulted and
the outcome it observed. Nothing is copied from agent-supplied descriptions.

The log is append-only by convention. It is not tamper-evident (no hash chain).
"""
import json
import os
import threading
import time
import uuid

from gateway import db

LOG_FILE = os.environ.get("EVIDENCE_FILE", "/evidence/gateway.jsonl")
_file_lock = threading.Lock()


def new(kind: str, flags: dict, **fields) -> dict:
    return {
        "evidence_id": uuid.uuid4().hex,
        "ts": time.time(),
        "kind": kind,
        "who": None,              # execution, definition, version, credential ids
        "on_behalf_of": None,
        "task": None,
        "decision": None,         # allow | deny
        "reasons": [],
        "policy": None,           # version, hash, source (opa | cached_decision)
        "facts": None,
        "approval": None,
        "result_state": None,     # confirmed | not_performed | unknown
        "lab_protections_off": sorted(name for name, on in flags.items() if not on),
        **fields,
    }


def identify(record: dict, cred: dict):
    record["who"] = {
        "execution": cred["sub"],
        "definition": cred["agent"]["definition"],
        "version": cred["agent"]["version"],
        "credential": cred["jti"],
        "parent_credential": cred["parent"],
        "delegation_chain": cred["chain"],
    }
    record["on_behalf_of"] = cred["delegator"]
    record["task"] = cred["task"]


def write(record: dict):
    db.execute("INSERT INTO evidence (record) VALUES (%s)", (db.Jsonb(record),))
    with _file_lock, open(LOG_FILE, "a", encoding="utf-8") as log:
        log.write(json.dumps(record, ensure_ascii=False) + "\n")


def read(task_id: str | None) -> list[dict]:
    if task_id:
        rows = db.many("SELECT record FROM evidence WHERE record->>'task' = %s ORDER BY id", (task_id,))
    else:
        rows = db.many("SELECT record FROM evidence ORDER BY id")
    return [row["record"] for row in rows]
