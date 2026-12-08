# Decision policy of the lab. Evaluated by OPA for every tool call.
#
# Input (built by the gateway, never by the agent):
#   credential: verified claims (actions, resources, delegator, task, ...)
#   request:    {service, action, args}
#   facts:      {delegator_on_shift}
#   approval:   {valid}  - true only if the gateway verified a bound approval
#   flags:      experiment switches for the negative controls
package lab.authz

import rego.v1

policy_version := "1.0.0"

per_purchase_limit := 1000

# Actions that need a human approval in addition to being permitted.
approval_required := {{"service": "records", "action": "send_summary"}}

cred := input.credential

req := input.request

default resource := ""

resource := sprintf("patient:%s", [req.args.patient]) if req.service in {"records", "scheduling"}

resource := sprintf("ward:%s", [req.args.ward]) if req.service == "purchasing"

action_in_task if req.action in cred.actions

resource_in_task if resource in cred.resources

# Negative control: the resource limit of the task is not checked.
resource_in_task if input.flags.resource_restriction == false

is_purchase if {
	req.service == "purchasing"
	req.action == "buy"
}

within_purchase_limit if not is_purchase

within_purchase_limit if {
	is_purchase
	is_number(req.args.amount)
	req.args.amount > 0
	req.args.amount <= per_purchase_limit
}

delegator_on_shift if input.facts.delegator_on_shift == true

default needs_approval := false

needs_approval if {"service": req.service, "action": req.action} in approval_required

approval_valid if input.approval.valid == true

permitted if {
	action_in_task
	resource_in_task
	within_purchase_limit
	delegator_on_shift
}

default allow := false

allow if {
	permitted
	not needs_approval
}

# An approval completes a permitted action. It never replaces "permitted".
allow if {
	permitted
	needs_approval
	approval_valid
}

# Negative control: an approval overrides a prohibition.
allow if {
	input.flags.approval_cannot_override == false
	approval_valid
}

reasons contains "action_not_in_task" if not action_in_task

reasons contains "resource_not_in_task" if not resource_in_task

reasons contains "per_purchase_limit_exceeded" if not within_purchase_limit

reasons contains "delegator_not_on_shift" if not delegator_on_shift

reasons contains "approval_required" if {
	permitted
	needs_approval
	not approval_valid
}

# What this action costs against the task budget. The cumulative limit itself
# is enforced by the gateway inside a database transaction, not here.
default cost := 0

cost := req.args.amount if {
	is_purchase
	is_number(req.args.amount)
}

decision := {
	"allow": allow,
	"reasons": reasons,
	"needs_approval": needs_approval,
	"resource": resource,
	"cost": cost,
	"policy_version": policy_version,
}
