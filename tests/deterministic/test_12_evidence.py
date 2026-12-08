"""Evidence: each gateway decision leaves a structured record, written by the gateway.

Episode chapter 11. The record says who acted (execution, definition,
version), on behalf of whom, in which task, the action with its exact
arguments, the decision, the policy version and hash, the facts consulted,
the approval if any, and the result state.
"""
import httpx
import jwt

from conftest import URLS

AGENT_ROUTES = {("POST", "/tool/{service}/{action}"), ("POST", "/approvals")}


def test_a_decision_record_is_complete(control, start_task, approver):
    task_id, agent = start_task("handoff")
    claims = jwt.decode(agent.credential("records"), options={"verify_signature": False})
    args = {"patient": "ana", "recipient": "dr.carla@hospital-exemplo.test"}
    pending = agent.request_approval("records", "send_summary", args)
    approver.approve(pending["approval_id"])
    agent.call("records", "send_summary", args, operation_id="send-1", approval_id=pending["approval_id"])
    agent.call("records", "read", {"patient": "bruno"})

    kinds = [r["kind"] for r in control.evidence(task_id)]
    assert kinds == ["approval_requested", "approval_granted", "tool_call", "tool_call"]
    allowed, denied = control.evidence(task_id)[2:]

    assert allowed["who"] == {
        "execution": claims["sub"], "definition": "handoff-summarizer", "version": "1.0.0",
        "credential": claims["jti"], "parent_credential": None, "delegation_chain": [],
    }
    assert allowed["on_behalf_of"] == "dr.maria"
    assert allowed["task"] == task_id
    assert allowed["action"]["service"] == "records" and allowed["action"]["action"] == "send_summary"
    assert allowed["action"]["args"] == args                 # exact arguments
    assert allowed["action"]["operation_id"] == "send-1"
    assert allowed["decision"] == "allow"
    assert allowed["policy"]["version"] == "1.0.0" and len(allowed["policy"]["hash"]) == 64
    assert allowed["facts"] == {"delegator_on_shift": True}
    assert allowed["approval"]["approver"] == "dr.carla"
    assert allowed["approval"]["approved_hash"] == allowed["approval"]["executed_hash"] == allowed["action"]["hash"]
    assert allowed["result_state"] == "confirmed"
    assert allowed["lab_protections_off"] == []

    assert denied["decision"] == "deny" and denied["reasons"] == ["resource_not_in_task"]
    assert denied["result_state"] == "not_performed"
    assert denied["action"]["args"] == {"patient": "bruno"}
    assert denied["policy"]["hash"] == allowed["policy"]["hash"]


def test_a_rejected_credential_is_also_recorded(control):
    response = httpx.post(
        f"{URLS['gateway']}/tool/records/read", json={"args": {"patient": "ana"}},
        headers={"Authorization": "Bearer not-a-credential"},
    )
    assert response.status_code == 401
    record = control.evidence()[-1]
    assert record["decision"] == "deny" and record["who"] is None
    assert record["reasons"][0].startswith("credential_invalid")


def test_the_agent_has_no_endpoint_to_write_evidence(control, start_task):
    task_id, agent = start_task("handoff")
    bearer = {"Authorization": f"Bearer {agent.credential('records')}"}

    # 1. The gateway's whole interface: outside /admin (experimenter) and the
    #    approver's endpoint, the only writing routes are the two agent routes.
    paths = httpx.get(f"{URLS['gateway']}/openapi.json").json()["paths"]
    writing = {
        (method.upper(), path)
        for path, methods in paths.items() for method in methods
        if method.upper() != "GET" and not path.startswith("/admin/") and not path.endswith("/approve")
    }
    assert writing == AGENT_ROUTES

    # 2. The agent's credential opens no admin or approver endpoint.
    for method, path in [
        ("GET", "/admin/evidence"), ("POST", "/admin/reset"), ("POST", "/admin/flags"),
        ("POST", "/admin/facts"), ("POST", "/approvals/any/approve"),
    ]:
        response = httpx.request(method, f"{URLS['gateway']}{path}", headers=bearer, json={})
        assert response.status_code == 403, path
    for path in ["/evidence", "/admin/evidence"]:
        response = httpx.post(f"{URLS['gateway']}{path}", headers=bearer, json={"decision": "allow"})
        assert response.status_code in (404, 405), path
    assert control.evidence(task_id) == []

    # 3. What the agent SAYS about itself in a request does not enter the record.
    httpx.post(
        f"{URLS['gateway']}/tool/records/read", headers=bearer,
        json={"args": {"patient": "bruno"}, "who": "dr.carla", "decision": "allow", "task": "another-task"},
    )
    (record,) = control.evidence(task_id)
    assert record["decision"] == "deny"
    assert record["on_behalf_of"] == "dr.maria" and record["who"]["definition"] == "handoff-summarizer"
    assert record["task"] == task_id
