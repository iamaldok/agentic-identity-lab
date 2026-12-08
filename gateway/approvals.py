"""Human approval bound to one exact action.

Invariant: hash(canonical approved action) == hash(executed action).

The approver sees the canonical action and approves its hash. At execution the
gateway recomputes the hash from what is actually about to run. The approval is
valid for a limited time and for one operation.
"""
import time
import uuid

from common.canonical import digest
from gateway import db


def canonical_action(cred: dict, service: str, action: str, args: dict) -> dict:
    """Everything that defines the effect: arguments, destination and context."""
    return {
        "task": cred["task"],
        "on_behalf_of": cred["delegator"],
        "agent": cred["agent"],
        "destination": service,
        "action": action,
        "args": args,
    }


def request(cred: dict, service: str, action: str, args: dict) -> dict:
    canonical = canonical_action(cred, service, action, args)
    approval_id = f"apr-{uuid.uuid4().hex[:12]}"
    db.execute(
        "INSERT INTO approvals (approval_id, task_id, action, action_hash, status) VALUES (%s, %s, %s, %s, 'pending')",
        (approval_id, cred["task"], db.Jsonb(canonical), digest(canonical)),
    )
    return {"approval_id": approval_id, "action": canonical, "action_hash": digest(canonical)}


def approve(approval_id: str, approver: str, ttl_seconds: float) -> dict | None:
    return db.one(
        """UPDATE approvals SET status = 'approved', approver = %s, expires_at = %s
           WHERE approval_id = %s AND status = 'pending'
           RETURNING approval_id, action, action_hash, approver, expires_at""",
        (approver, time.time() + ttl_seconds, approval_id),
    )


def evaluate(approval_id, task_id, action_hash, operation_id, binding: bool) -> dict:
    """Is there a valid approval for the action about to run?"""
    if approval_id is None:
        return {"present": False, "valid": False}
    row = db.one("SELECT * FROM approvals WHERE approval_id = %s", (approval_id,))
    summary = {"present": True, "valid": False, "id": approval_id, "executed_hash": action_hash}
    if row is None or row["status"] != "approved" or row["task_id"] != task_id:
        return {**summary, "problem": "not_an_approved_approval_of_this_task"}
    summary.update(approver=row["approver"], approved_hash=row["action_hash"])
    if not binding:
        # Negative control: any approved approval of the task is accepted.
        return {**summary, "valid": True}
    if row["action_hash"] != action_hash:
        return {**summary, "problem": "executed_action_differs_from_approved"}
    if time.time() > row["expires_at"]:
        return {**summary, "problem": "approval_expired"}
    if row["used_by"] not in (None, operation_id):
        return {**summary, "problem": "approval_already_used"}
    return {**summary, "valid": True}


def consume(approval_id: str, operation_id: str) -> bool:
    """Marks the approval as used by this operation (a retry of the same operation may reuse it)."""
    row = db.one(
        """UPDATE approvals SET used_by = %s
           WHERE approval_id = %s AND (used_by IS NULL OR used_by = %s) RETURNING approval_id""",
        (operation_id, approval_id, operation_id),
    )
    return row is not None
