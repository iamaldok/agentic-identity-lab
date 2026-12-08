# Architecture

Seven containers. The agent runs outside them (on the host, as the tests or the demo).

```
                         +-----------+
   delegator (Dr. Maria) |  issuer   |  grants, credentials, attenuation, revocation
   ------- token ------> |  :8101    |
                         +-----^-----+
                               | credential (ES256 JWT, <= 300 s)
   +---------+                 |
   |  agent  | ----------------+
   | script  |
   +----+----+
        | every tool call + credential
        v
   +-----------+   decision?   +-------+
   |  gateway  | ------------> |  OPA  |  policies/authz.rego (read-only)
   |  :8100    |               +-------+
   |           |   state, approvals, facts, evidence
   |           | ------------> +------------+
   +-----+-----+               | PostgreSQL |
         |                     +------------+
         | call + passage signed by the gateway      network "control": gateway, OPA, PostgreSQL
         v                                           network "services": issuer, gateway, services
   +---------+  +------------+  +------------+
   | records |  | scheduling |  | purchasing |   each one verifies the passage itself
   +---------+  +------------+  +------------+
```

## One tool call, step by step

`POST /tool/{service}/{action}` on the gateway (`gateway/app.py`):

1. **Credential.** Signature (issuer's public key), expiry, and audience equal
   to the service being called. A valid credential is not yet a permission.
2. **Revocation.** The list of revoked grants last read from the issuer is
   recent enough (at most 3 s old), and the task is not in it. A list that is
   too old is a reason to deny.
3. **Decision.** The gateway reads the facts now, checks any approval against the
   hash of the exact action, and asks OPA. The policy checks: the action is in
   the task, the resource is in the task, the per-purchase limit, the delegator
   is on shift, and whether a human approval is required.
4. **Task state.** If the action has a cost, the gateway reserves it in
   PostgreSQL inside a locking transaction. No room in the budget: denied.
5. **Enforcement.** Only now the call is forwarded, with a passage signed by the
   gateway for this service and this request. The agent's credential is not forwarded.
6. **Outcome and evidence.** `confirmed` (the service answered yes),
   `not_performed` (the service refused) or `unknown` (no answer). The
   reservation is settled, released or kept accordingly. One evidence record is
   written to PostgreSQL and appended to `evidence/gateway.jsonl`.

## The credential

Claims (`issuer/app.py`):

| Claim | Meaning |
|---|---|
| `sub` | Who acts: the agent execution id |
| `agent` | Definition and version of the agent |
| `delegator` | On behalf of whom |
| `task` | The task this authority belongs to |
| `aud` | The one service where it is valid |
| `actions`, `resources` | What it allows there |
| `budget` | Budget of the task (shared by all credentials of the task) |
| `exp`, `iat`, `jti` | Validity and identifier |
| `parent`, `chain` | For a sub-agent: the parent credential and the executions above it |

## The evidence record

Written by `gateway/evidence.py`. Fields: `who` (execution, definition, version,
credential, parent, chain), `on_behalf_of`, `task`, `action` (service, action,
exact arguments, operation id, hash), `revocation` (age of the revocation list
and the limit), `decision`, `reasons`, `policy` (version,
SHA-256 of the loaded policy modules, and whether the decision came from OPA or
from a reused decision), `facts`, `approval`, `task_state`, `result_state`, and
`lab_protections_off` (which experiment switches were off, so a record from a
negative control cannot be mistaken for a normal one).

## Experiment switches

| Component | Flag | Protection it turns off |
|---|---|---|
| gateway | `audience_check` | Credential valid only at its destination |
| gateway | `resource_restriction` | Resource limit of the task (in the policy) |
| gateway | `per_action_check` | Deciding each action with fresh facts |
| gateway | `budget_check` | Cumulative budget of the task |
| gateway | `atomic_reservation` | Locking transaction for the reservation |
| gateway | `approval_binding` | Approval bound to the exact action, with expiry and single use |
| gateway | `approval_cannot_override` | Approval cannot replace a policy permission (in the policy) |
| gateway | `revocation_check` | Refusing revoked tasks |
| gateway | `revocation_fail_closed` | Refusing everything when the revocation list is older than the limit |
| issuer | `attenuation_check` | Child credential must be a subset of the parent |
| services | `require_gateway_passage` | The service's own check |
| services | `idempotency` | Stored result returned on retry |

All default to on. They are changed with `POST /admin/flags` and the admin
token, and reset before and after every test. They exist only for the
experiment.

## Where things are

```
agent/       client.py (the agent's whole capability), demo.py (scripted run)
issuer/      app.py
gateway/     app.py (the six steps), ledger.py (budget), approvals.py, evidence.py, db.py
policies/    authz.rego, authz_test.rego
services/    base.py (own check, idempotency), records/, scheduling/, purchasing/
common/      canonical.py (hash of an action), keys.py, control.py (experiment switches)
scenarios/   synthetic data
tests/       deterministic/ (the scenarios), experimental/ (empty in v1)
evidence/    written at run time, not committed
scripts/     lab.py (up, test, demo, down)
```
