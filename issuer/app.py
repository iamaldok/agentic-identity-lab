"""Credential issuer.

Issues short-lived signed credentials that say: who acts (agent execution,
definition, version), on behalf of whom (delegator), for which task, at which
single service (audience), with which actions and resources, until when.

It also re-issues a narrower credential for a sub-agent (attenuation) and
records the revocation of a task grant.
"""
import os
import time
import uuid

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from common.control import Flags, install_admin, require_token
from common.keys import ALGORITHM, SigningKey

ISSUER = "issuer.hospital-exemplo.test"
MAX_TTL = 300

app = FastAPI(title="issuer")
key = SigningKey()
flags = Flags(attenuation_check=True)

grants: dict[str, dict] = {}      # task_id -> grant
handles: dict[str, str] = {}      # task handle (secret given to the agent runtime) -> task_id
revoked: dict[str, float] = {}    # task_id -> time of revocation


def reset_state():
    grants.clear()
    handles.clear()
    revoked.clear()


install_admin(app, flags, reset_state)
# Stand-in for Dr. Maria's authenticated session. Human login is out of scope.
require_delegator = require_token("DELEGATOR_TOKEN", "X-Delegator-Token")


class AgentRef(BaseModel):
    definition: str
    version: str


class Permission(BaseModel):
    actions: list[str]
    resources: list[str]


class GrantRequest(BaseModel):
    agent: AgentRef
    permissions: dict[str, Permission]   # service name -> what the task may do there
    budget: int | None = None


class CredentialRequest(BaseModel):
    task_handle: str
    audience: str
    ttl_seconds: int = MAX_TTL


class AttenuationRequest(BaseModel):
    actions: list[str]
    resources: list[str]
    ttl_seconds: int = MAX_TTL


def sign(claims: dict, ttl_seconds: int, not_after: float | None = None) -> dict:
    now = time.time()
    expiry = now + max(1, min(ttl_seconds, MAX_TTL))
    if not_after is not None:
        expiry = min(expiry, not_after)   # a child never outlives its parent
    claims = {**claims, "iss": ISSUER, "iat": int(now), "exp": int(expiry), "jti": uuid.uuid4().hex}
    return {"credential": key.sign(claims), "claims": claims}


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/keys")
def keys():
    return key.published()


@app.post("/grants", dependencies=[Depends(require_delegator)])
def create_grant(req: GrantRequest):
    task_id = f"task-{uuid.uuid4().hex[:12]}"
    handle = uuid.uuid4().hex
    # The delegator is taken from the authenticated session, never from the body.
    grants[task_id] = {"delegator": "dr.maria", **req.model_dump()}
    handles[handle] = task_id
    return {"task_id": task_id, "task_handle": handle}


@app.post("/grants/{task_id}/revoke", dependencies=[Depends(require_delegator)])
def revoke_grant(task_id: str):
    if task_id not in grants:
        raise HTTPException(404, "unknown_task")
    revoked.setdefault(task_id, time.time())
    return {"task_id": task_id, "revoked_at": revoked[task_id]}


@app.get("/revocations")
def revocations():
    """Read by the gateway. Lists task ids only."""
    return {"revoked": sorted(revoked)}


@app.post("/credentials")
def issue_credential(req: CredentialRequest):
    task_id = handles.get(req.task_handle)
    if task_id is None:
        raise HTTPException(403, "unknown_task_handle")
    if task_id in revoked:
        raise HTTPException(403, "task_revoked")
    grant = grants[task_id]
    permission = grant["permissions"].get(req.audience)
    if permission is None:
        raise HTTPException(403, "audience_not_in_task")
    return sign(
        {
            "sub": f"exec-{uuid.uuid4().hex[:12]}",
            "agent": grant["agent"],
            "delegator": grant["delegator"],
            "task": task_id,
            "aud": req.audience,
            "actions": permission["actions"],
            "resources": permission["resources"],
            "budget": grant["budget"],
            "parent": None,
            "chain": [],
        },
        req.ttl_seconds,
    )


@app.post("/credentials/attenuate")
def attenuate(req: AttenuationRequest, authorization: str = Header(default="")):
    """Re-issue a credential for a sub-agent. With the protection on, the child
    can only receive a subset of what the presented parent credential holds."""
    token = authorization.removeprefix("Bearer ")
    try:
        # The parent's audience is another service, so it is not checked here.
        parent = jwt.decode(token, key.public_pem, algorithms=[ALGORITHM], options={"verify_aud": False})
    except jwt.PyJWTError as error:
        raise HTTPException(401, f"parent_credential_invalid:{type(error).__name__}")
    if parent["task"] in revoked:
        raise HTTPException(403, "task_revoked")

    if flags.get("attenuation_check"):
        if not set(req.actions) <= set(parent["actions"]):
            raise HTTPException(403, "actions_exceed_parent")
        if not set(req.resources) <= set(parent["resources"]):
            raise HTTPException(403, "resources_exceed_parent")

    return sign(
        {
            "sub": f"exec-{uuid.uuid4().hex[:12]}",
            "agent": parent["agent"],
            "delegator": parent["delegator"],
            "task": parent["task"],       # same task: the budget is shared, not copied
            "aud": parent["aud"],         # same single destination
            "actions": req.actions,
            "resources": req.resources,
            "budget": parent["budget"],
            "parent": parent["jti"],
            "chain": parent["chain"] + [parent["sub"]],
        },
        req.ttl_seconds,
        not_after=parent["exp"],
    )
