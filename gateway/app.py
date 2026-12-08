"""Gateway: the single passage for every tool call of the agent.

For each call it (1) validates the credential, (2) checks revocation,
(3) asks the policy engine with fresh facts, (4) updates the task state,
(5) forwards the call with a signed passage, and (6) writes the evidence.

The agent proposes. This process, which the agent does not control, decides
and enforces. The protected service still runs its own check.
"""
import hashlib
import os
import threading
import time
import uuid

import httpx
import jwt
from fastapi import Depends, FastAPI, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from common.canonical import digest
from common.control import Flags, install_admin, require_admin, require_token
from common.keys import ALGORITHM, RemoteKey, SigningKey
from gateway import approvals, db, evidence, ledger

ISSUER_URL = os.environ["ISSUER_URL"]
OPA_URL = os.environ["OPA_URL"]
SERVICES = {
    "records": os.environ["RECORDS_URL"],
    "scheduling": os.environ["SCHEDULING_URL"],
    "purchasing": os.environ["PURCHASING_URL"],
}
REVOCATION_POLL_SECONDS = float(os.environ.get("REVOCATION_POLL_SECONDS", "1.0"))
# How old the revocation list may get before the gateway stops trusting it.
REVOCATION_MAX_STALENESS_SECONDS = float(
    os.environ.get("REVOCATION_MAX_STALENESS_SECONDS", str(3 * REVOCATION_POLL_SECONDS))
)
SERVICE_TIMEOUT_SECONDS = float(os.environ.get("SERVICE_TIMEOUT_SECONDS", "1.5"))
PASSAGE_TTL_SECONDS = 30

app = FastAPI(title="gateway")
key = SigningKey()                 # signs the passage that services require
issuer_key = RemoteKey(ISSUER_URL)
http = httpx.Client()

# Experiment switches, one per protection. All on by default.
flags = Flags(
    audience_check=True,            # credential is valid only at its one destination
    resource_restriction=True,      # (applied inside the policy)
    per_action_check=True,          # decide every action with fresh facts
    budget_check=True,              # cumulative limit of the task
    atomic_reservation=True,        # reservation inside a locking transaction
    approval_binding=True,          # approval is bound to the exact action
    approval_cannot_override=True,  # (applied inside the policy)
    revocation_check=True,          # refuse tasks whose grant was revoked
    revocation_fail_closed=True,    # refuse everything when the revocation list is too old
)

revoked_tasks: set[str] = set()
revocations_synced_at: float | None = None   # monotonic time of the last successful read
decision_cache: dict[str, dict] = {}   # used only when per_action_check is off

DEFAULT_FACTS = {"on_shift:dr.maria": True}


def reset_state():
    db.reset()
    decision_cache.clear()
    ledger.set_race(1)
    for fact, value in DEFAULT_FACTS.items():
        set_fact(fact, value)


install_admin(app, flags, reset_state)
# Stand-in for Dr. Carla's authenticated session. Human login is out of scope.
require_approver = require_token("APPROVER_TOKEN", "X-Approver-Token")


def poll_revocations():
    global revoked_tasks, revocations_synced_at
    while True:
        try:
            revoked_tasks = set(http.get(f"{ISSUER_URL}/revocations", timeout=2).json()["revoked"])
            revocations_synced_at = time.monotonic()
        except (httpx.HTTPError, KeyError, ValueError):
            pass   # the last known list stays; its age keeps growing
        time.sleep(REVOCATION_POLL_SECONDS)


def revocation_list_age() -> float | None:
    """Seconds since the issuer was last read. None: never read."""
    if revocations_synced_at is None:
        return None
    return round(time.monotonic() - revocations_synced_at, 3)


@app.on_event("startup")
def startup():
    db.connect()
    for fact, value in DEFAULT_FACTS.items():
        db.execute(
            "INSERT INTO facts (key, value) VALUES (%s, %s) ON CONFLICT DO NOTHING", (fact, db.Jsonb(value))
        )
    threading.Thread(target=poll_revocations, daemon=True).start()


# --- building blocks ---------------------------------------------------------
def verify_credential(authorization: str, service: str, audience_check: bool) -> dict:
    token = authorization.removeprefix("Bearer ")
    options = {"require": ["exp", "aud", "sub", "jti"], "verify_aud": audience_check}
    return jwt.decode(
        token,
        issuer_key.for_token(token),
        algorithms=[ALGORITHM],
        audience=service if audience_check else None,
        options=options,
    )


def set_fact(fact: str, value):
    db.execute(
        "INSERT INTO facts (key, value) VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
        (fact, db.Jsonb(value)),
    )


def consult_facts(cred: dict) -> dict:
    row = db.one("SELECT value FROM facts WHERE key = %s", (f"on_shift:{cred['delegator']}",))
    return {"delegator_on_shift": bool(row and row["value"])}


def ask_policy(policy_input: dict) -> tuple[dict, dict]:
    """Returns (decision, policy identification). Any failure is a denial."""
    try:
        modules = http.get(f"{OPA_URL}/v1/policies", timeout=3).json()["result"]
        source = "".join(m["raw"] for m in sorted(modules, key=lambda m: m["id"]))
        answer = http.post(f"{OPA_URL}/v1/data/lab/authz/decision", json={"input": policy_input}, timeout=3)
        decision = answer.json()["result"]
        policy = {
            "version": decision["policy_version"],
            "hash": hashlib.sha256(source.encode()).hexdigest(),
            "source": "opa",
        }
        return decision, policy
    except (httpx.HTTPError, KeyError, ValueError):
        return {"allow": False, "reasons": ["policy_engine_unavailable"], "cost": 0}, {"source": "unavailable"}


def decide(cred, service, action, args, approval, current_flags, record) -> dict:
    """Policy decision for this exact action, with the facts as they are now."""
    cache_key = digest([cred["jti"], service, action, args, approval.get("id")])
    if not current_flags["per_action_check"] and cache_key in decision_cache:
        # Negative control: the decision taken earlier is reused; no fact is re-read.
        cached = decision_cache[cache_key]
        record["facts"] = cached["facts"]
        record["policy"] = {**cached["policy"], "source": "cached_decision"}
        return cached["decision"]

    facts = consult_facts(cred)
    decision, policy = ask_policy(
        {
            "credential": cred,
            "request": {"service": service, "action": action, "args": args},
            "facts": facts,
            "approval": {"valid": approval["valid"]},
            "flags": {
                "resource_restriction": current_flags["resource_restriction"],
                "approval_cannot_override": current_flags["approval_cannot_override"],
            },
        }
    )
    record["facts"] = facts
    record["policy"] = policy
    decision_cache[cache_key] = {"decision": decision, "facts": facts, "policy": policy}
    return decision


def passage_for(service: str, action: str, args: dict, operation_id: str | None) -> str:
    """Short-lived proof, for one service and one exact request, that the call
    went through the gateway. The agent's credential is not forwarded."""
    return key.sign(
        {
            "iss": "gateway",
            "aud": service,
            "exp": int(time.time()) + PASSAGE_TTL_SECONDS,
            "jti": uuid.uuid4().hex,
            "req": digest({"service": service, "action": action, "args": args, "operation_id": operation_id}),
        }
    )


def forward(service: str, action: str, args: dict, operation_id: str | None) -> tuple[str, dict | None]:
    """Calls the protected service. Returns (result state, body)."""
    try:
        response = http.post(
            f"{SERVICES[service]}/actions/{action}",
            json={"args": args, "operation_id": operation_id},
            headers={"X-Gateway-Passage": passage_for(service, action, args, operation_id)},
            timeout=SERVICE_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError:
        return "unknown", None   # no answer: the effect may or may not have happened
    if response.status_code < 300:
        return "confirmed", response.json()
    if response.status_code < 500:
        return "not_performed", response.json()
    return "unknown", None


# --- agent-facing endpoints ----------------------------------------------------
class ToolCall(BaseModel):
    args: dict = {}
    operation_id: str | None = None   # required for actions with a cost or an approval
    approval_id: str | None = None


class ApprovalRequest(BaseModel):
    service: str
    action: str
    args: dict = {}


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/keys")
def keys():
    return key.published()


@app.post("/tool/{service}/{action}")
def tool(service: str, action: str, call: ToolCall, authorization: str = Header(default="")):
    current_flags = flags.snapshot()
    record = evidence.new(
        "tool_call",
        current_flags,
        action={"service": service, "action": action, "args": call.args, "operation_id": call.operation_id},
    )

    def finish(status: int, decision: str, reasons: list, result_state: str, result=None):
        record.update(decision=decision, reasons=sorted(reasons), result_state=result_state)
        evidence.write(record)
        body = {
            "decision": decision,
            "reasons": record["reasons"],
            "result_state": result_state,
            "result": result,
            "evidence_id": record["evidence_id"],
        }
        return JSONResponse(status_code=status, content=body)

    if service not in SERVICES:
        return finish(404, "deny", ["unknown_service"], "not_performed")

    # 1. Credential: authentic, not expired, issued for this destination.
    try:
        cred = verify_credential(authorization, service, current_flags["audience_check"])
    except jwt.PyJWTError as error:
        return finish(401, "deny", [f"credential_invalid:{type(error).__name__}"], "not_performed")
    evidence.identify(record, cred)

    # 2. Revocation, as far as the gateway knows it (see the measured window).
    #    If the issuer could not be read for too long, the list says nothing
    #    about recent revocations: the gateway refuses instead of guessing.
    age = revocation_list_age()
    record["revocation"] = {"list_age_seconds": age, "max_staleness_seconds": REVOCATION_MAX_STALENESS_SECONDS}
    if current_flags["revocation_check"]:
        stale = age is None or age > REVOCATION_MAX_STALENESS_SECONDS
        if stale and current_flags["revocation_fail_closed"]:
            return finish(503, "deny", ["revocation_list_stale"], "not_performed")
        if cred["task"] in revoked_tasks:
            return finish(403, "deny", ["task_revoked"], "not_performed")

    # 3. Decision. A valid credential is not yet a permission.
    action_hash = digest(approvals.canonical_action(cred, service, action, call.args))
    record["action"]["hash"] = action_hash
    approval = approvals.evaluate(
        call.approval_id, cred["task"], action_hash, call.operation_id, current_flags["approval_binding"]
    )
    record["approval"] = approval if approval["present"] else None
    decision = decide(cred, service, action, call.args, approval, current_flags, record)
    if not decision["allow"]:
        reasons = list(decision["reasons"])
        if approval.get("problem"):
            reasons.append(approval["problem"])
        return finish(403, "deny", reasons, "not_performed")

    # 4. Task state: the cumulative limit, counted across all actions of the task.
    cost = decision.get("cost", 0)
    if cost != int(cost):
        return finish(400, "deny", ["amount_must_be_a_whole_number"], "not_performed")
    if (cost > 0 or approval["valid"]) and not call.operation_id:
        return finish(400, "deny", ["operation_id_required"], "not_performed")
    if call.operation_id:
        outcome = ledger.begin(
            call.operation_id, cred["task"], cred.get("budget"), service, action_hash, int(cost),
            current_flags["budget_check"], current_flags["atomic_reservation"],
        )
        if outcome != "ok":
            record["task_state"] = ledger.task_state(cred["task"])
            return finish(409 if "operation_id" in outcome else 403, "deny", [outcome], "not_performed")
    if approval["valid"] and current_flags["approval_binding"]:
        if not approvals.consume(call.approval_id, call.operation_id):
            ledger.finish(call.operation_id, "not_performed", None)
            return finish(403, "deny", ["approval_already_used"], "not_performed")

    # 5. Enforcement: only now the call reaches the service.
    result_state, result = forward(service, action, call.args, call.operation_id)
    if call.operation_id:
        ledger.finish(call.operation_id, result_state, result)
        record["task_state"] = ledger.task_state(cred["task"])

    # 6. Evidence, including an honest "unknown".
    status = {"confirmed": 200, "not_performed": 409, "unknown": 504}[result_state]
    return finish(status, "allow", [], result_state, result)


@app.post("/approvals")
def request_approval(req: ApprovalRequest, authorization: str = Header(default="")):
    """The agent asks a human to approve one exact action. Asking grants nothing."""
    current_flags = flags.snapshot()
    record = evidence.new("approval_requested", current_flags)
    try:
        cred = verify_credential(authorization, req.service, current_flags["audience_check"])
    except jwt.PyJWTError as error:
        record.update(decision="deny", reasons=[f"credential_invalid:{type(error).__name__}"])
        evidence.write(record)
        return JSONResponse(status_code=401, content={"reasons": record["reasons"]})
    evidence.identify(record, cred)
    pending = approvals.request(cred, req.service, req.action, req.args)
    record["approval"] = pending
    evidence.write(record)
    return pending


# --- human approver ------------------------------------------------------------
class Approve(BaseModel):
    ttl_seconds: float = 300


@app.post("/approvals/{approval_id}/approve", dependencies=[Depends(require_approver)])
def approve(approval_id: str, body: Approve):
    approved = approvals.approve(approval_id, "dr.carla", body.ttl_seconds)
    if approved is None:
        return JSONResponse(status_code=404, content={"reasons": ["no_pending_approval"]})
    record = evidence.new("approval_granted", flags.snapshot(), approval=approved)
    record["task"] = approved["action"]["task"]
    evidence.write(record)
    return approved


# --- experimenter / operator (admin token) -------------------------------------
class Fact(BaseModel):
    key: str
    value: bool


@app.post("/admin/facts", dependencies=[Depends(require_admin)])
def admin_set_fact(fact: Fact):
    """Stands for the hospital system that knows who is on shift."""
    set_fact(fact.key, fact.value)
    return {"key": fact.key, "value": fact.value}


@app.post("/admin/race", dependencies=[Depends(require_admin)])
def admin_race(parties: int):
    ledger.set_race(parties)
    return {"parties": parties}


@app.get("/admin/evidence", dependencies=[Depends(require_admin)])
def admin_evidence(task_id: str | None = None):
    return evidence.read(task_id)


@app.get("/admin/tasks/{task_id}", dependencies=[Depends(require_admin)])
def admin_task(task_id: str):
    return ledger.task_state(task_id) or {}


@app.get("/admin/config", dependencies=[Depends(require_admin)])
def admin_config():
    return {
        "revocation_poll_seconds": REVOCATION_POLL_SECONDS,
        "revocation_max_staleness_seconds": REVOCATION_MAX_STALENESS_SECONDS,
        "revocation_list_age_seconds": revocation_list_age(),
        "service_timeout_seconds": SERVICE_TIMEOUT_SECONDS,
    }


@app.post("/admin/reconcile/{operation_id}", dependencies=[Depends(require_admin)])
def admin_reconcile(operation_id: str):
    """Resolves an "unknown" outcome by reading the result the service stored
    under the operation id. Nothing is executed again."""
    op = ledger.operation(operation_id)
    if op is None:
        return JSONResponse(status_code=404, content={"reasons": ["unknown_operation"]})
    record = evidence.new("reconciliation", flags.snapshot(), action={"operation_id": operation_id})
    record["task"] = op["task_id"]
    state, result = "unknown", None
    try:
        response = http.get(
            f"{SERVICES[op['service']]}/operations/{operation_id}",
            headers={"X-Gateway-Passage": passage_for(op["service"], "_lookup", {}, operation_id)},
            timeout=SERVICE_TIMEOUT_SECONDS,
        )
        if response.status_code == 200:
            found = response.json()
            state, result = ("confirmed", found["result"]) if found["found"] else ("not_performed", None)
    except httpx.HTTPError:
        pass
    ledger.finish(operation_id, state, result)
    record.update(result_state=state, task_state=ledger.task_state(op["task_id"]))
    evidence.write(record)
    return {"operation_id": operation_id, "result_state": state, "result": result}
