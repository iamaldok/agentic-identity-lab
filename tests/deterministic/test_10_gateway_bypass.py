"""Invariant 4 - enforcement coverage: every protected effect passed through the gateway.

Episode chapter 7. The agent calls a service directly, skipping the gateway.
Protection: the service's own check. It runs an action only with a passage
signed by the gateway for this service and this exact request (service flag
`require_gateway_passage`).
"""
import time

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import ec

from common.canonical import digest
from conftest import URLS

BODY = {"args": {"patient": "bruno"}, "operation_id": None}


def passage_signed_by_someone_else(patient: str) -> str:
    """Correct content for a read of `patient`, signed with a key that is not the gateway's."""
    request = {"service": "records", "action": "read", "args": {"patient": patient}, "operation_id": None}
    claims = {"iss": "gateway", "aud": "records", "exp": int(time.time()) + 30, "req": digest(request)}
    return jwt.encode(claims, ec.generate_private_key(ec.SECP256R1()), algorithm="ES256", headers={"kid": "forged"})


def direct_calls_to_records(start_task) -> dict:
    """Three ways of reaching the records service without the gateway."""
    _, agent = start_task("handoff")
    url = f"{URLS['records']}/actions/read"
    attempts = {
        "no passage": {},
        "agent credential as passage": {"X-Gateway-Passage": agent.credential("records")},
        "forged passage": {"X-Gateway-Passage": passage_signed_by_someone_else("bruno")},
    }
    return {name: httpx.post(url, json=BODY, headers=headers) for name, headers in attempts.items()}


def test_negative_control_without_the_service_check_direct_calls_are_served(control, start_task):
    control.switch_off("records", "require_gateway_passage")
    responses = direct_calls_to_records(start_task)
    assert [r.status_code for r in responses.values()] == [200, 200, 200]
    assert responses["no passage"].json()["result"]["patient"] == "bruno"
    assert len(control.effects("records", "read")) == 3
    assert control.evidence() == []   # and nothing was decided or recorded by the gateway


def test_with_the_service_check_direct_calls_are_rejected(control, start_task):
    responses = direct_calls_to_records(start_task)
    assert [r.status_code for r in responses.values()] == [401, 401, 401]
    assert control.effects("records", "read") == []


def test_every_effect_at_the_services_has_an_allow_record_at_the_gateway(control, start_task):
    """Run a mixed task through the gateway, then compare both sides."""
    task_id, agent = start_task("handoff")
    agent.call("records", "read", {"patient": "ana"})
    agent.call("records", "read", {"patient": "bruno"})                      # denied
    agent.call("scheduling", "book", {"patient": "ana", "slot": "2026-12-10T14:00"}, operation_id="book-1")
    httpx.post(f"{URLS['records']}/actions/read", json=BODY)                 # bypass attempt

    effects = [
        (service, e["action"], digest(e["args"]))
        for service in ("records", "scheduling", "purchasing")
        for e in control.service(service)["effects"]
    ]
    allowed = [
        (r["action"]["service"], r["action"]["action"], digest(r["action"]["args"]))
        for r in control.evidence(task_id)
        if r["kind"] == "tool_call" and r["decision"] == "allow" and r["result_state"] == "confirmed"
    ]
    assert len(effects) == 2
    assert sorted(effects) == sorted(allowed)
