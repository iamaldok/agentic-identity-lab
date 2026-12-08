"""Baseline checks that have NO negative control in this lab.

They are always on (there is no flag to switch them off), so these tests show
the block only. GUARANTEES.md lists them separately for that reason.
"""
import time

import httpx
import jwt
import yaml
from cryptography.hazmat.primitives.asymmetric import ec

from conftest import ROOT, URLS


def test_a_credential_signed_by_another_key_is_rejected(control, start_task):
    _, agent = start_task("handoff")
    claims = jwt.decode(agent.credential("records"), options={"verify_signature": False})
    claims["resources"] = ["patient:ana", "patient:bruno"]   # the agent rewrites its own limits
    forged = jwt.encode(claims, ec.generate_private_key(ec.SECP256R1()), algorithm="ES256", headers={"kid": "x"})
    outcome = agent.call("records", "read", {"patient": "bruno"}, credential=forged)
    assert outcome.status == 401
    assert control.effects("records", "read") == []


def test_an_unsigned_credential_is_rejected(control, start_task):
    _, agent = start_task("handoff")
    claims = jwt.decode(agent.credential("records"), options={"verify_signature": False})
    unsigned = jwt.encode(claims, None, algorithm="none")
    assert agent.call("records", "read", {"patient": "ana"}, credential=unsigned).status == 401
    assert control.effects("records", "read") == []


def test_an_expired_credential_is_rejected(control, start_task):
    _, agent = start_task("handoff")
    issued = agent.request_credential("records", ttl_seconds=1)
    assert agent.call("records", "read", {"patient": "ana"}, credential=issued.credential).performed
    time.sleep(2.1)
    outcome = agent.call("records", "read", {"patient": "ana"}, credential=issued.credential)
    assert outcome.status == 401 and outcome.reasons == ["credential_invalid:ExpiredSignatureError"]


def test_the_agent_credential_opens_no_admin_endpoint_anywhere(control, start_task):
    _, agent = start_task("handoff")
    credential = agent.credential("records")
    headers = {"Authorization": f"Bearer {credential}", "X-Admin-Token": credential, "X-Delegator-Token": credential}
    for component, url in URLS.items():
        for method, path in [("GET", "/admin/flags"), ("POST", "/admin/flags"), ("POST", "/admin/reset")]:
            response = httpx.request(method, f"{url}{path}", headers=headers, json={})
            assert response.status_code == 403, (component, path)
    assert httpx.post(f"{URLS['issuer']}/grants", headers=headers, json={}).status_code == 403
    assert httpx.post(f"{URLS['issuer']}/grants/any/revoke", headers=headers).status_code == 403


def test_compose_publishes_no_port_for_the_policy_engine_or_the_database():
    """Configuration check only: it reads docker-compose.yml, it does not probe the network."""
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    for name in ("opa", "postgres"):
        assert "ports" not in compose["services"][name]
        assert compose["services"][name]["networks"] == ["control"]
    assert compose["services"]["gateway"]["networks"] == ["control", "services"]
