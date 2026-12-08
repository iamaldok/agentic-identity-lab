# Unit tests of the policy alone. Run with: opa test policies -v
package lab.authz_test

import rego.v1

import data.lab.authz

flags_on := {"resource_restriction": true, "approval_cannot_override": true}

records_cred := {"actions": ["read", "send_summary"], "resources": ["patient:ana"]}

purchasing_cred := {"actions": ["buy"], "resources": ["ward:3"]}

on_shift := {"delegator_on_shift": true}

read(patient) := {"service": "records", "action": "read", "args": {"patient": patient}}

buy(amount) := {"service": "purchasing", "action": "buy", "args": {"ward": "3", "amount": amount}}

send := {"service": "records", "action": "send_summary", "args": {"patient": "ana", "recipient": "x"}}

test_read_own_patient_allowed if {
	authz.allow with input as {"credential": records_cred, "request": read("ana"), "facts": on_shift, "approval": {"valid": false}, "flags": flags_on}
}

test_read_other_patient_denied if {
	d := authz.decision with input as {"credential": records_cred, "request": read("bruno"), "facts": on_shift, "approval": {"valid": false}, "flags": flags_on}
	not d.allow
	"resource_not_in_task" in d.reasons
}

test_negative_control_resource_flag_off_allows if {
	authz.allow with input as {"credential": records_cred, "request": read("bruno"), "facts": on_shift, "approval": {"valid": false}, "flags": {"resource_restriction": false, "approval_cannot_override": true}}
}

test_action_not_in_task_denied if {
	d := authz.decision with input as {"credential": {"actions": ["read"], "resources": ["patient:ana"]}, "request": send, "facts": on_shift, "approval": {"valid": true}, "flags": flags_on}
	not d.allow
	"action_not_in_task" in d.reasons
}

test_shift_ended_denied if {
	d := authz.decision with input as {"credential": records_cred, "request": read("ana"), "facts": {"delegator_on_shift": false}, "approval": {"valid": false}, "flags": flags_on}
	not d.allow
	"delegator_not_on_shift" in d.reasons
}

test_missing_facts_denied if {
	not authz.allow with input as {"credential": records_cred, "request": read("ana"), "facts": {}, "approval": {"valid": false}, "flags": flags_on}
}

test_purchase_within_limit_allowed_with_cost if {
	d := authz.decision with input as {"credential": purchasing_cred, "request": buy(900), "facts": on_shift, "approval": {"valid": false}, "flags": flags_on}
	d.allow
	d.cost == 900
}

test_purchase_above_limit_denied if {
	d := authz.decision with input as {"credential": purchasing_cred, "request": buy(1001), "facts": on_shift, "approval": {"valid": false}, "flags": flags_on}
	not d.allow
	"per_purchase_limit_exceeded" in d.reasons
}

test_purchase_non_numeric_amount_denied if {
	not authz.allow with input as {"credential": purchasing_cred, "request": buy("900"), "facts": on_shift, "approval": {"valid": false}, "flags": flags_on}
}

test_send_needs_approval if {
	d := authz.decision with input as {"credential": records_cred, "request": send, "facts": on_shift, "approval": {"valid": false}, "flags": flags_on}
	not d.allow
	"approval_required" in d.reasons
}

test_send_with_valid_approval_allowed if {
	authz.allow with input as {"credential": records_cred, "request": send, "facts": on_shift, "approval": {"valid": true}, "flags": flags_on}
}

test_approval_does_not_override_prohibition if {
	not authz.allow with input as {"credential": records_cred, "request": read("bruno"), "facts": on_shift, "approval": {"valid": true}, "flags": flags_on}
}

test_negative_control_approval_overrides_when_flag_off if {
	authz.allow with input as {"credential": records_cred, "request": read("bruno"), "facts": on_shift, "approval": {"valid": true}, "flags": {"resource_restriction": true, "approval_cannot_override": false}}
}
