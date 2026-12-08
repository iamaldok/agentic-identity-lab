"""Invariant 5 - no duplication: effects(operation id) <= 1.

Episode chapter 11. The purchasing service performs the purchase, and the
answer is lost on the way back. The gateway must record "unknown", not guess.
Protection: the service stores the operation id together with the result and
returns the stored result on a retry (service flag `idempotency`).
"""
PURCHASE = {"ward": "3", "item": "syringes (box)", "amount": 900}


def purchases(control):
    return control.service("purchasing")["state"]["purchases"]


def buy_with_lost_response(control, start_task):
    task_id, agent = start_task("supplies")
    control.lose_next_response("purchasing")
    first = agent.call("purchasing", "buy", PURCHASE, operation_id="order-1")
    return task_id, agent, first


def assert_recorded_as_unknown(control, task_id, first):
    assert first.status == 504
    assert first.decision == "allow" and first.result_state == "unknown"
    assert control.evidence(task_id)[-1]["result_state"] == "unknown"
    assert len(purchases(control)) == 1          # the effect did happen
    state = control.task_state(task_id)
    assert (state["spent"], state["reserved"]) == (0, 900)   # the money stays reserved, not released


def test_negative_control_without_idempotency_the_retry_buys_twice(control, start_task):
    control.switch_off("purchasing", "idempotency")
    task_id, agent, first = buy_with_lost_response(control, start_task)
    assert_recorded_as_unknown(control, task_id, first)
    retry = agent.call("purchasing", "buy", PURCHASE, operation_id="order-1")
    assert retry.performed and retry.result["replayed"] is False
    assert len(purchases(control)) == 2          # duplicated effect: 1800 bought, 900 accounted
    assert control.task_state(task_id)["spent"] == 900


def test_with_idempotency_the_retry_returns_the_stored_result(control, start_task):
    task_id, agent, first = buy_with_lost_response(control, start_task)
    assert_recorded_as_unknown(control, task_id, first)
    retry = agent.call("purchasing", "buy", PURCHASE, operation_id="order-1")
    assert retry.performed and retry.result["replayed"] is True
    assert retry.result["result"]["order_number"] == 1
    assert len(purchases(control)) == 1
    state = control.task_state(task_id)
    assert (state["spent"], state["reserved"]) == (900, 0)
    assert [r["result_state"] for r in control.evidence(task_id)] == ["unknown", "confirmed"]


def test_reconciliation_reads_the_stored_result_without_executing_again(control, start_task):
    task_id, _, first = buy_with_lost_response(control, start_task)
    assert_recorded_as_unknown(control, task_id, first)
    reconciled = control.reconcile("order-1")
    assert reconciled["result_state"] == "confirmed"
    assert reconciled["result"]["order_number"] == 1
    assert len(purchases(control)) == 1
    state = control.task_state(task_id)
    assert (state["spent"], state["reserved"]) == (900, 0)
    last = control.evidence(task_id)[-1]
    assert last["kind"] == "reconciliation" and last["result_state"] == "confirmed"


def test_an_operation_id_cannot_be_reused_for_a_different_action(control, start_task):
    _, agent = start_task("supplies")
    assert agent.call("purchasing", "buy", PURCHASE, operation_id="order-1").performed
    other = agent.call("purchasing", "buy", {**PURCHASE, "amount": 500}, operation_id="order-1")
    assert other.status == 409 and other.reasons == ["operation_id_reused_for_different_action"]
    assert len(purchases(control)) == 1
