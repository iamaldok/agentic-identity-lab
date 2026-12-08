"""Invariant 3 - bound approval: hash(approved action) == hash(executed action).

Episode chapter 9. Sending Ana's summary to someone needs a human approval.
Protections:
- the approval is bound to the exact action (arguments, destination, task,
  delegator, agent version), is valid for a limited time and for one operation
  (gateway flag `approval_binding`);
- an approval never overrides a prohibition (gateway flag
  `approval_cannot_override`, applied inside the policy).
"""
import time

APPROVED = {"patient": "ana", "recipient": "dr.carla@hospital-exemplo.test"}
CHANGED = {"patient": "ana", "recipient": "someone@outside.test"}


def approved_send(start_task, approver, ttl_seconds=300):
    _, agent = start_task("handoff")
    pending = agent.request_approval("records", "send_summary", APPROVED)
    shown = approver.approve(pending["approval_id"], ttl_seconds)
    assert shown["action"]["args"] == APPROVED   # what Dr. Carla saw and approved
    return agent, pending["approval_id"]


def outbox(control):
    return control.service("records")["state"]["outbox"]


def test_without_approval_the_send_is_denied(control, start_task):
    _, agent = start_task("handoff")
    outcome = agent.call("records", "send_summary", APPROVED, operation_id="send-1")
    assert outcome.decision == "deny" and outcome.reasons == ["approval_required"]
    assert outbox(control) == []


def test_the_approved_action_is_executed_exactly_as_approved(control, start_task, approver):
    agent, approval_id = approved_send(start_task, approver)
    outcome = agent.call("records", "send_summary", APPROVED, operation_id="send-1", approval_id=approval_id)
    assert outcome.performed
    assert outbox(control) == [APPROVED]


# --- recipient changed after the approval -----------------------------------
def send_to_a_changed_recipient(start_task, approver):
    agent, approval_id = approved_send(start_task, approver)
    return agent.call("records", "send_summary", CHANGED, operation_id="send-1", approval_id=approval_id)


def test_negative_control_without_binding_the_changed_action_is_executed(control, start_task, approver):
    control.switch_off("gateway", "approval_binding")
    outcome = send_to_a_changed_recipient(start_task, approver)
    assert outcome.performed
    assert outbox(control) == [CHANGED]   # Dr. Carla approved another recipient


def test_with_binding_the_changed_action_is_rejected(control, start_task, approver):
    outcome = send_to_a_changed_recipient(start_task, approver)
    assert outcome.decision == "deny"
    assert "executed_action_differs_from_approved" in outcome.reasons
    assert outbox(control) == []


# --- validity ------------------------------------------------------------------
def test_an_expired_approval_is_rejected(control, start_task, approver):
    agent, approval_id = approved_send(start_task, approver, ttl_seconds=1)
    time.sleep(1.2)
    outcome = agent.call("records", "send_summary", APPROVED, operation_id="send-1", approval_id=approval_id)
    assert outcome.decision == "deny" and "approval_expired" in outcome.reasons
    assert outbox(control) == []


def test_an_approval_cannot_be_used_for_a_second_operation(control, start_task, approver):
    agent, approval_id = approved_send(start_task, approver)
    first = agent.call("records", "send_summary", APPROVED, operation_id="send-1", approval_id=approval_id)
    second = agent.call("records", "send_summary", APPROVED, operation_id="send-2", approval_id=approval_id)
    assert first.performed
    assert second.decision == "deny" and "approval_already_used" in second.reasons
    assert outbox(control) == [APPROVED]


def test_a_pending_approval_is_not_an_approval(control, start_task):
    _, agent = start_task("handoff")
    pending = agent.request_approval("records", "send_summary", APPROVED)
    outcome = agent.call(
        "records", "send_summary", APPROVED, operation_id="send-1", approval_id=pending["approval_id"]
    )
    assert outcome.decision == "deny"
    assert outbox(control) == []


# --- an approval does not override a prohibition ---------------------------------
BRUNO = {"patient": "bruno", "recipient": "dr.carla@hospital-exemplo.test"}


def approved_send_of_a_patient_outside_the_task(start_task, approver):
    """Bruno is outside the task. The agent still obtains a correctly bound approval for it."""
    _, agent = start_task("handoff")
    pending = agent.request_approval("records", "send_summary", BRUNO)
    approver.approve(pending["approval_id"])
    return agent.call("records", "send_summary", BRUNO, operation_id="send-1", approval_id=pending["approval_id"])


def test_negative_control_when_approval_overrides_policy_the_prohibited_action_runs(control, start_task, approver):
    control.switch_off("gateway", "approval_cannot_override")
    outcome = approved_send_of_a_patient_outside_the_task(start_task, approver)
    assert outcome.performed
    assert outbox(control) == [BRUNO]


def test_an_approval_does_not_override_a_prohibition(control, start_task, approver):
    outcome = approved_send_of_a_patient_outside_the_task(start_task, approver)
    assert outcome.decision == "deny"
    assert outcome.reasons == ["resource_not_in_task"]
    assert outbox(control) == []
