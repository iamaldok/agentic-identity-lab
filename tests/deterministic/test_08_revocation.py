"""Scenario: the task grant is revoked while the agent is running.

Episode chapter 10. Protection: the gateway refuses tasks whose grant was
revoked (gateway flag `revocation_check`). The gateway learns about revocations
by polling the issuer, so there is a window. The test MEASURES it and writes
the numbers to evidence/revocation-window.json. It is not zero.
"""
import json
import time

from conftest import ROOT

TRIALS = 5


def test_negative_control_without_revocation_check_the_old_credential_keeps_working(control, delegator, start_task):
    control.switch_off("gateway", "revocation_check")
    task_id, agent = start_task("handoff")
    assert agent.call("records", "read", {"patient": "ana"}).performed
    delegator.revoke(task_id)
    time.sleep(3 * control.gateway_config()["revocation_poll_seconds"])
    assert agent.call("records", "read", {"patient": "ana"}).performed   # until the credential expires


def test_with_revocation_check_new_actions_are_blocked_after_a_measured_window(control, delegator, start_task):
    poll = control.gateway_config()["revocation_poll_seconds"]
    trials = []
    for n in range(TRIALS):
        task_id, agent = start_task("handoff")
        assert agent.call("records", "read", {"patient": "ana"}).performed
        time.sleep(0.23 * n)   # revoke at different moments of the polling cycle
        delegator.revoke(task_id)
        revoked_at = time.monotonic()

        allowed_after_revocation, last_allowed = 0, 0.0
        while True:
            outcome = agent.call("records", "read", {"patient": "ana"})
            elapsed = time.monotonic() - revoked_at
            if outcome.decision == "deny":
                assert outcome.reasons == ["task_revoked"]
                break
            allowed_after_revocation += 1
            last_allowed = elapsed
            assert elapsed < poll + 5, "revocation never reached the gateway"
        trials.append(
            {
                "first_denial_after_seconds": round(elapsed, 3),
                "last_allowed_after_seconds": round(last_allowed, 3),
                "actions_allowed_after_revocation": allowed_after_revocation,
            }
        )
        # Once blocked, it stays blocked, and the issuer issues nothing new for the task.
        assert agent.call("records", "read", {"patient": "ana"}).decision == "deny"
        assert agent.request_credential("records").reason == "task_revoked"

    windows = [t["first_denial_after_seconds"] for t in trials]
    report = {
        "what": "time from the issuer accepting the revocation to the first denial at the gateway",
        "configuration": {"revocation_poll_seconds": poll, "propagation": "gateway polls the issuer"},
        "trials": trials,
        "min_seconds": min(windows),
        "max_seconds": max(windows),
        "measured_at_unix": int(time.time()),
    }
    (ROOT / "evidence" / "revocation-window.json").write_text(json.dumps(report, indent=2))
    print("\nrevocation window:", json.dumps(report))
    assert max(windows) < poll + 2   # bounded by the polling interval plus processing time
