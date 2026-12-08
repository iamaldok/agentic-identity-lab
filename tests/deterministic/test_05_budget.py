"""Invariant 2 - cumulative limit: spent + reserved <= budget (sequential case).

Episode chapter 9. Four purchases of 900. Each one respects the per-purchase
limit (1000). The task budget is 3000. Protection: the gateway keeps the state
of the task and counts across actions (gateway flag `budget_check`).
"""
PURCHASE = {"ward": "3", "item": "gloves (box)", "amount": 900}


def four_purchases_of_900(control, start_task):
    task_id, agent = start_task("supplies")
    outcomes = [agent.call("purchasing", "buy", PURCHASE, operation_id=f"buy-{n}") for n in range(1, 5)]
    total = sum(p["amount"] for p in control.service("purchasing")["state"]["purchases"])
    return task_id, outcomes, total


def test_negative_control_without_task_state_every_purchase_passes(control, start_task):
    control.switch_off("gateway", "budget_check")
    _, outcomes, total = four_purchases_of_900(control, start_task)
    assert [o.performed for o in outcomes] == [True, True, True, True]
    assert total == 3600   # above the 3000 budget, each step individually "allowed"


def test_with_task_state_the_fourth_purchase_is_denied(control, start_task):
    task_id, outcomes, total = four_purchases_of_900(control, start_task)
    assert [o.performed for o in outcomes] == [True, True, True, False]
    assert outcomes[3].decision == "deny"
    assert outcomes[3].reasons == ["task_budget_exceeded"]
    assert total == 2700
    state = control.task_state(task_id)
    assert (state["budget"], state["spent"], state["reserved"]) == (3000, 2700, 0)


def test_per_purchase_limit_is_a_separate_rule(control, start_task):
    _, agent = start_task("supplies")
    outcome = agent.call("purchasing", "buy", {**PURCHASE, "amount": 1001}, operation_id="buy-big")
    assert outcome.decision == "deny" and outcome.reasons == ["per_purchase_limit_exceeded"]
