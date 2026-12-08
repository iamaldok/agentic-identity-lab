"""Scenario: the shift ends in the middle of the task.

Episode chapter 7. Protection: each action is decided again with the facts as
they are now (gateway flag `per_action_check`). Without it the gateway reuses
the decision it took when the task started.
"""


def read_before_and_after_the_shift_ends(control, start_task):
    task_id, agent = start_task("handoff")
    before = agent.call("records", "read", {"patient": "ana"})
    assert before.performed
    control.set_fact("on_shift:dr.maria", False)   # the fact changes; credential and request do not
    after = agent.call("records", "read", {"patient": "ana"})
    return task_id, after


def test_negative_control_without_per_action_check_the_stale_decision_is_reused(control, start_task):
    control.switch_off("gateway", "per_action_check")
    task_id, after = read_before_and_after_the_shift_ends(control, start_task)
    assert after.performed
    record = control.evidence(task_id)[-1]
    assert record["policy"]["source"] == "cached_decision"
    assert record["facts"] == {"delegator_on_shift": True}   # the fact it believed, no longer true


def test_with_per_action_check_the_new_request_is_denied(control, start_task):
    task_id, after = read_before_and_after_the_shift_ends(control, start_task)
    assert after.decision == "deny"
    assert after.reasons == ["delegator_not_on_shift"]
    record = control.evidence(task_id)[-1]
    assert record["policy"]["source"] == "opa"
    assert record["facts"] == {"delegator_on_shift": False}
    assert len(control.effects("records", "read")) == 1
