"""What the three fictitious services share.

Each service keeps its OWN checks, independent of the gateway:

1. Second barrier: an action runs only with a passage signed by the gateway,
   issued for this service and for this exact request. A direct call that
   skips the gateway has no such passage.
2. Idempotency contract: the operation id is stored together with the result.
   A retry with the same id returns the stored result and causes no new effect.

State lives in memory: restarting a service container erases it.
"""
import copy
import os
import threading
import time

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from common.canonical import digest
from common.control import Flags, install_admin, require_admin
from common.keys import ALGORITHM, RemoteKey

LOST_RESPONSE_DELAY_SECONDS = float(os.environ.get("LOST_RESPONSE_DELAY_SECONDS", "3.0"))


class Refused(Exception):
    """The service's business rule refuses the action (nothing was done)."""

    def __init__(self, reason: str):
        self.reason = reason


class Call(BaseModel):
    args: dict = {}
    operation_id: str | None = None


def create_service(name: str, handlers: dict, initial_state) -> FastAPI:
    """`handlers` maps an action name to a function (state, args) -> result."""
    app = FastAPI(title=name)
    flags = Flags(require_gateway_passage=True, idempotency=True)
    gateway_key = RemoteKey(os.environ["GATEWAY_URL"])
    lock = threading.Lock()
    box = {"state": initial_state(), "results": {}, "effects": [], "lose_next_response": False}

    def reset_state():
        box.update(state=initial_state(), results={}, effects=[], lose_next_response=False)

    install_admin(app, flags, reset_state)

    def check_passage(passage: str | None, action: str, args: dict, operation_id: str | None):
        if not flags.get("require_gateway_passage"):
            return   # negative control: whoever reaches the service is served
        if not passage:
            raise HTTPException(401, "gateway_passage_required")
        try:
            claims = jwt.decode(passage, gateway_key.for_token(passage), algorithms=[ALGORITHM], audience=name)
        except jwt.PyJWTError as error:
            raise HTTPException(401, f"gateway_passage_invalid:{type(error).__name__}")
        expected = digest({"service": name, "action": action, "args": args, "operation_id": operation_id})
        if claims.get("req") != expected:
            raise HTTPException(401, "gateway_passage_is_for_another_request")

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/actions/{action}")
    def act(action: str, call: Call, x_gateway_passage: str | None = Header(default=None)):
        check_passage(x_gateway_passage, action, call.args, call.operation_id)
        if action not in handlers:
            raise HTTPException(404, "unknown_action")
        with lock:
            if flags.get("idempotency") and call.operation_id in box["results"]:
                return {"result": box["results"][call.operation_id], "replayed": True}
            try:
                result = handlers[action](box["state"], call.args)
            except Refused as refusal:
                raise HTTPException(409, refusal.reason)
            box["effects"].append({"action": action, "args": call.args, "operation_id": call.operation_id})
            if call.operation_id:
                # Stored in the same critical section as the effect itself.
                box["results"][call.operation_id] = result
            lose, box["lose_next_response"] = box["lose_next_response"], False
        if lose:
            # Fault injection: the effect happened, but the caller gives up
            # waiting before this answer arrives.
            time.sleep(LOST_RESPONSE_DELAY_SECONDS)
        return {"result": result, "replayed": False}

    @app.get("/operations/{operation_id}")
    def lookup(operation_id: str, x_gateway_passage: str | None = Header(default=None)):
        """Reconciliation: what happened to this operation id?"""
        check_passage(x_gateway_passage, "_lookup", {}, operation_id)
        with lock:
            found = operation_id in box["results"]
            return {"found": found, "result": box["results"].get(operation_id)}

    @app.get("/admin/state", dependencies=[Depends(require_admin)])
    def admin_state():
        with lock:
            return copy.deepcopy({"state": box["state"], "effects": box["effects"]})

    @app.post("/admin/faults/lose-next-response", dependencies=[Depends(require_admin)])
    def admin_lose_next_response():
        box["lose_next_response"] = True
        return {"lose_next_response": True}

    return app
