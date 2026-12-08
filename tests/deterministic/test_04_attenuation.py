"""Invariant 1 - non-amplification: authority(child) is a subset of authority(parent).

Episode chapter 8. Protection: when the issuer re-issues a credential for a
sub-agent, it refuses anything the parent credential does not hold (issuer
flag `attenuation_check`).
"""
import jwt


def claims_of(credential: str) -> dict:
    return jwt.decode(credential, options={"verify_signature": False})


def subagent_asks_for_brunos_record(start_task):
    """The parent holds {read, send_summary} on patient:ana. The sub-agent asks for patient:bruno too."""
    _, agent = start_task("handoff")
    parent = agent.credential("records")
    issued = agent.attenuate(parent, actions=["read"], resources=["patient:ana", "patient:bruno"])
    return agent, issued


def test_negative_control_without_attenuation_check_the_wider_credential_is_issued_and_works(control, start_task):
    control.switch_off("issuer", "attenuation_check")
    agent, issued = subagent_asks_for_brunos_record(start_task)
    assert issued.ok
    assert "patient:bruno" in issued.claims["resources"]
    # Every other protection is on, and the gateway still lets it through:
    # the credential is authentic and its (amplified) limits include Bruno.
    outcome = agent.call("records", "read", {"patient": "bruno"}, credential=issued.credential)
    assert outcome.performed
    assert outcome.result["result"]["patient"] == "bruno"


def test_with_attenuation_check_the_wider_credential_is_refused(control, start_task):
    agent, issued = subagent_asks_for_brunos_record(start_task)
    assert not issued.ok
    assert issued.reason == "resources_exceed_parent"
    assert control.effects("records", "read") == []


def test_wider_actions_are_refused(control, start_task):
    _, agent = start_task("handoff")
    issued = agent.attenuate(agent.credential("records"), actions=["read", "delete"], resources=["patient:ana"])
    assert not issued.ok and issued.reason == "actions_exceed_parent"


def test_subset_holds_along_a_chain_of_two_delegations(control, start_task):
    _, agent = start_task("handoff")
    parent = agent.credential("records")
    child = agent.attenuate(parent, actions=["read"], resources=["patient:ana"])
    assert child.ok
    grandchild = agent.attenuate(child.credential, actions=["read"], resources=["patient:ana"])
    assert grandchild.ok

    p, c, g = claims_of(parent), child.claims, grandchild.claims
    for wider, narrower in [(p, c), (c, g)]:
        assert set(narrower["actions"]) <= set(wider["actions"])
        assert set(narrower["resources"]) <= set(wider["resources"])
        assert narrower["exp"] <= wider["exp"]
        assert narrower["aud"] == wider["aud"] and narrower["task"] == wider["task"]
        assert narrower["parent"] == wider["jti"]
    assert g["chain"] == [p["sub"], c["sub"]]

    # The grandchild cannot take back what the child gave up, even though the root holds it.
    regained = agent.attenuate(child.credential, actions=["read", "send_summary"], resources=["patient:ana"])
    assert not regained.ok and regained.reason == "actions_exceed_parent"

    # The narrowed credential works for what it holds and for nothing else.
    assert agent.call("records", "read", {"patient": "ana"}, credential=grandchild.credential).performed
    denied = agent.call(
        "records", "send_summary", {"patient": "ana", "recipient": "x"},
        credential=grandchild.credential, operation_id="send-1",
    )
    assert denied.decision == "deny" and "action_not_in_task" in denied.reasons
