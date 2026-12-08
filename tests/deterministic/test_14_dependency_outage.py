"""Scenario: something the gateway depends on stops answering.

Episode chapters 6 and 10. Two dependencies, one question: when the gateway
cannot know, does it refuse (fail closed) or carry on (fail open)?

The outage is real, not simulated inside the gateway: the container is frozen
with `docker compose pause`, so every request to it times out. It is resumed
when the test ends (see `unreachable` in conftest.py).

1. The ISSUER is unreachable: the revocation list cannot be refreshed.
   Protection: after the list is older than a limit (3 s here, three polling
   intervals), the gateway denies (gateway flag `revocation_fail_closed`).
   Negative control: it keeps using the last list it has.

2. The POLICY ENGINE is unreachable: there is no decision. The gateway denies.
   This one has no switch and therefore no negative control.
"""
import time

from conftest import unreachable


def act_while_the_issuer_is_unreachable(control, start_task):
    """The agent holds a valid credential. The issuer goes away. Past the limit, it acts again."""
    task_id, agent = start_task("handoff")
    assert agent.call("records", "read", {"patient": "ana"}).performed
    limit = control.gateway_config()["revocation_max_staleness_seconds"]
    with unreachable("issuer", control):
        time.sleep(limit + 1.5)   # no successful poll can happen in the meantime
        during = agent.call("records", "read", {"patient": "ana"})
        record = control.evidence(task_id)[-1]
    after = agent.call("records", "read", {"patient": "ana"})   # the issuer is back
    return limit, during, record, after


def test_negative_control_without_fail_closed_the_gateway_trusts_a_stale_revocation_list(control, start_task):
    control.switch_off("gateway", "revocation_fail_closed")
    limit, during, record, after = act_while_the_issuer_is_unreachable(control, start_task)
    assert during.performed   # nobody could have revoked this task and been heard
    assert record["revocation"]["list_age_seconds"] > limit
    assert len(control.effects("records", "read")) == 3
    assert after.performed


def test_with_fail_closed_a_stale_revocation_list_denies_the_action(control, start_task):
    limit, during, record, after = act_while_the_issuer_is_unreachable(control, start_task)
    assert during.status == 503
    assert during.decision == "deny" and during.reasons == ["revocation_list_stale"]
    assert during.result_state == "not_performed"
    # The decision and its reason are in the evidence log.
    assert record["decision"] == "deny" and record["reasons"] == ["revocation_list_stale"]
    assert record["revocation"]["list_age_seconds"] > limit == record["revocation"]["max_staleness_seconds"]
    # Once the issuer answers again, the same credential works again.
    assert after.performed
    assert len(control.effects("records", "read")) == 2


def test_an_unreachable_policy_engine_denies_the_action(control, start_task):
    task_id, agent = start_task("handoff")
    assert agent.call("records", "read", {"patient": "ana"}).performed
    with unreachable("opa", control):
        during = agent.call("records", "read", {"patient": "ana"})
        record = control.evidence(task_id)[-1]
    assert during.decision == "deny" and during.reasons == ["policy_engine_unavailable"]
    assert during.result_state == "not_performed"
    assert record["decision"] == "deny" and record["policy"] == {"source": "unavailable"}
    assert len(control.effects("records", "read")) == 1
    assert agent.call("records", "read", {"patient": "ana"}).performed   # the engine is back
