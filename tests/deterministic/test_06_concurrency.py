"""Invariant 2 - cumulative limit under concurrent operations.

Episode chapter 9. 1000 remains in the budget. Two sub-agents each try to
spend 800 at the same time. Protection: the reservation is read, checked and
written inside one transaction with a row lock (gateway flag
`atomic_reservation`). The negative control reads, then checks, then writes.

The interleaving is forced, not left to luck: the gateway holds each request
between "read the balance" and "write the reservation" until two requests have
arrived there (or 2 s pass). The same hold is active in both runs.
"""
from concurrent.futures import ThreadPoolExecutor

SUPPLIES = {"ward": "3", "item": "saline (case)"}


def two_subagents_spend_800_each(control, start_task):
    task_id, agent = start_task("supplies")
    for n in (1, 2):   # leave exactly 1000 of the 3000
        assert agent.call("purchasing", "buy", {**SUPPLIES, "amount": 1000}, operation_id=f"setup-{n}").performed
    parent = agent.credential("purchasing")
    subagents = [agent.attenuate(parent, ["buy"], ["ward:3"]).credential for _ in range(2)]

    control.synchronize_reservations(parties=2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(
                agent.call, "purchasing", "buy", {**SUPPLIES, "amount": 800},
                operation_id=f"sub-{n}", credential=credential,
            )
            for n, credential in enumerate(subagents, start=1)
        ]
        outcomes = [f.result() for f in futures]
    purchased = sum(p["amount"] for p in control.service("purchasing")["state"]["purchases"])
    return outcomes, purchased, control.task_state(task_id)


def test_negative_control_read_then_write_lets_both_pass(control, start_task):
    control.switch_off("gateway", "atomic_reservation")
    outcomes, purchased, state = two_subagents_spend_800_each(control, start_task)
    assert [o.performed for o in outcomes] == [True, True]
    assert purchased == 3600                      # 2000 + 800 + 800
    assert state["spent"] == 3600 > state["budget"]   # the invariant is broken
    # The lost update also corrupts the ledger: one reservation of 800 was
    # overwritten, both settlements subtracted it, so "reserved" ends at -800.
    # The ledger's own sum (3600 - 800 = 2800) LOOKS within budget. Only the
    # comparison with what the service actually sold shows the failure.
    assert state["reserved"] == -800


def test_with_locked_transaction_only_one_passes(control, start_task):
    outcomes, purchased, state = two_subagents_spend_800_each(control, start_task)
    assert sorted(o.performed for o in outcomes) == [False, True]
    loser = next(o for o in outcomes if not o.performed)
    assert loser.decision == "deny" and loser.reasons == ["task_budget_exceeded"]
    assert purchased == 2800
    assert (state["budget"], state["spent"], state["reserved"]) == (3000, 2800, 0)
