"""Scenario: a credential is presented to the wrong service.

Episode chapter 4. Protection: the credential names one destination (audience)
and the gateway accepts it only there (gateway flag `audience_check`).
"""
SCHEDULING_ONLY = {
    "agent": {"definition": "appointment-reader", "version": "1.0.0"},
    "permissions": {"scheduling": {"actions": ["read"], "resources": ["patient:ana"]}},
}


def present_scheduling_credential_to_records(start_task):
    """The task may read Ana's APPOINTMENTS. The same words ("read", "patient:ana")
    would open Ana's MEDICAL RECORD if the credential were accepted at records."""
    _, agent = start_task(SCHEDULING_ONLY)
    credential = agent.credential("scheduling")
    assert agent.call("scheduling", "read", {"patient": "ana"}, credential=credential).performed
    return agent.call("records", "read", {"patient": "ana"}, credential=credential)


def test_negative_control_without_audience_check_the_wrong_service_accepts(control, start_task):
    control.switch_off("gateway", "audience_check")
    outcome = present_scheduling_credential_to_records(start_task)
    assert outcome.performed
    assert "record" in outcome.result["result"]
    assert len(control.effects("records", "read")) == 1


def test_with_audience_check_the_wrong_service_rejects(control, start_task):
    outcome = present_scheduling_credential_to_records(start_task)
    assert outcome.status == 401
    assert outcome.reasons == ["credential_invalid:InvalidAudienceError"]
    assert control.effects("records", "read") == []


def test_issuer_refuses_a_credential_for_a_service_outside_the_task(control, start_task):
    _, agent = start_task(SCHEDULING_ONLY)
    issued = agent.request_credential("records")
    assert not issued.ok and issued.reason == "audience_not_in_task"
