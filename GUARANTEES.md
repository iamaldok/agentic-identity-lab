# Guarantees

What the lab claims, the test behind each claim, the negative control, and the
assumptions. Nothing here is a claim of invulnerability. Read together with
[THREAT-MODEL.md](THREAT-MODEL.md) and [LIMITATIONS.md](LIMITATIONS.md).

Status words: **Implemented** (code exists), **Tested** (an automated test
passed in the run below), **Demonstrated** (seen in the demo script, not
asserted), **Not tested**, **Out of scope**.

## The run these statuses refer to

| | |
|---|---|
| Date | 2026-12-08 (local time of the machine) |
| Command | `python scripts/lab.py test` |
| Configuration | The full stack in Docker Compose: 7 containers |
| Docker | Docker Desktop, engine 29.9.3, Linux containers, on Windows 11 |
| Policy engine | Open Policy Agent 1.23.0, official image `openpolicyagent/opa:1.23.0` (real OPA) |
| Database | PostgreSQL 17.12, official image `postgres:17-alpine` (real PostgreSQL) |
| Python | 3.13 in the containers (`python:3.13-slim`); 3.13.12 for pytest on the host |
| Libraries | FastAPI 0.115.6, PyJWT 2.10.1 (ES256), psycopg 3.2.3, httpx 0.28.1, pytest 8.3.4 |
| Language model | None |

Real output, policy unit tests (`opa test`):

```
PASS: 13/13
```

Real output, deterministic scenarios (pytest):

```
============================= 46 passed in 43.09s =============================
```

This run was made right after a full `down` and `up` (fresh containers, keys and
database). The same 46 tests had also passed in two earlier full runs on the
same day. No other configuration was run: no other operating
system, no other Docker version, no run without Docker.

## Invariant 1: non-amplification

**authority(child) ⊆ authority(parent)** along the tested delegation chain.
Authority here means: actions, resources, destination (audience), task and expiry.

| | |
|---|---|
| Status | **Tested** |
| Where enforced | Issuer, `POST /credentials/attenuate` (`issuer/app.py`) |
| Test | `test_04_attenuation.py` |
| Negative control | Issuer flag `attenuation_check` off: the sub-agent asked for `patient:bruno`, which the parent did not hold. **Observed: credential issued, and Bruno's record was read through the gateway with every other protection on.** |
| With the protection | **Observed: issuer refused (`resources_exceed_parent`); no read reached the service.** Wider actions also refused. In a chain root → child → grandchild, each link is a subset, and the grandchild could not regain an action the child had given up. |
| Assumptions | The issuer and its key are not compromised. Authority is exactly what the credential lists. |
| Not covered by a negative control | Expiry capping (child never outlives parent) and fixed audience/task are always on; they are asserted in the chain test but cannot be switched off. |
| Not tested | Chains longer than two; many siblings; a parent credential that expires during attenuation. |

## Invariant 2: cumulative limit

**spent + reserved ≤ budget** for a task, also under concurrent operations.

| | |
|---|---|
| Status | **Tested** (sequential and concurrent) |
| Where enforced | Gateway ledger in PostgreSQL (`gateway/ledger.py`): `SELECT ... FOR UPDATE`, check and update in one transaction |
| Tests | `test_05_budget.py`, `test_06_concurrency.py` |
| Negative control, sequential | Gateway flag `budget_check` off: four purchases of 900 with budget 3000. **Observed: all four performed, total 3600.** |
| With the protection, sequential | **Observed: three performed, fourth denied (`task_budget_exceeded`), total 2700, ledger spent 2700 / reserved 0.** |
| Negative control, concurrent | Gateway flag `atomic_reservation` off (read, then check, then write, no lock), 1000 left, two sub-agents spend 800 each at the same time. **Observed: both performed, total 3600.** The ledger was also corrupted by the lost update: spent 3600, reserved -800. |
| With the protection, concurrent | **Observed: exactly one performed, the other denied, total 2800, ledger spent 2800 / reserved 0.** |
| How the race is made deterministic | The gateway holds each request between reading the balance and writing the reservation until two requests have arrived there, or 2 s pass. The same hold is active in both runs. With the lock, the second request cannot arrive (it waits for the row), so the first proceeds after the timeout. |
| Assumptions | Every action with a cost goes through this gateway and this database. PostgreSQL row locks work as documented. The cost of an action is what the policy says it is. |
| Not tested | More than two concurrent requests; more than one gateway process; a gateway crash between reservation and settlement (the reservation would stay). |

Only dimensions that are counted are bounded. The lab counts money per task and
nothing else (not the number of records read, not the number of messages).

## Invariant 3: bound approval

**hash(canonical approved action) == hash(executed action)**, and the approval
is within its validity.

The canonical action includes: task, delegator, agent definition and version,
destination service, action name and all arguments (`gateway/approvals.py`),
serialized as JSON with sorted keys and hashed with SHA-256.

| | |
|---|---|
| Status | **Tested** |
| Where enforced | Gateway, before the policy decision and again before forwarding |
| Test | `test_07_approval_binding.py` |
| Negative control | Gateway flag `approval_binding` off: the recipient was changed after Dr. Carla approved. **Observed: the summary was sent to the changed recipient.** |
| With the protection | **Observed: rejected (`executed_action_differs_from_approved`); outbox empty.** The unchanged action was executed once, as approved. |
| Validity | **Observed: an approval expired after 1 s was rejected; an approval already used by one operation was rejected for a second; a pending (not approved) approval was not accepted.** These three have no separate negative control: the single flag switches hash, expiry and single use together. |
| Approval does not override a prohibition | Gateway flag `approval_cannot_override` off: a correctly approved send of Bruno's summary (outside the task). **Observed: sent.** With the protection: **observed: denied (`resource_not_in_task`).** |
| Assumptions | The approver sees the same canonical action that is hashed. The gateway database is not altered. |
| Not tested | What a human actually understands from the approval screen (there is no screen); floats and Unicode edge cases in the canonical form (it is not RFC 8785). |

## Invariant 4: enforcement coverage

**Every protected effect passed through the control boundary.**

| | |
|---|---|
| Status | **Tested**, for the three services of the lab |
| Where enforced | Each service's own check (`services/base.py`): a passage signed by the gateway, for this service and this exact request |
| Test | `test_10_gateway_bypass.py` |
| Negative control | Service flag `require_gateway_passage` off: three direct calls to the records service (no passage; the agent's credential used as passage; a passage with correct content signed by another key). **Observed: all three served (HTTP 200), Bruno's record returned, and the gateway's evidence log empty.** |
| With the protection | **Observed: all three rejected (HTTP 401); no effect at the service.** |
| Both sides compared | After a mixed run (allowed, denied and bypass attempts), **observed: the effects recorded by the services were exactly the actions with an "allow / confirmed" record at the gateway.** |
| Assumptions | The gateway's private key stays in the gateway. Every tool that can cause an effect implements this check. |
| Not tested | Network isolation (the test reads `docker-compose.yml` to confirm OPA and PostgreSQL publish no port; it does not probe the network). A passage captured in transit and replayed within its 30 s lifetime. |

A tool without the check is outside this invariant. Coverage is a property of
the whole set of tools, and the lab only shows it for three.

## Invariant 5: no duplication

**effects(operation id) ≤ 1** for services that implement the idempotency
contract: the service stores the operation id together with the result and
returns the stored result on a retry.

| | |
|---|---|
| Status | **Tested** |
| Where enforced | Each service (`services/base.py`); the gateway rejects reuse of an operation id for a different action |
| Test | `test_09_idempotency.py` |
| Ambiguous result | The service performs the purchase, and the response does not arrive before the gateway's 1.5 s timeout. **Observed: the gateway answered 504, wrote result state `unknown` in the evidence, and kept the 900 reserved (not released, not spent).** |
| Negative control | Service flag `idempotency` off, retry with the same operation id. **Observed: two purchases (1800 bought, 900 accounted).** |
| With the protection | **Observed: the retry returned the stored result (`replayed: true`, same order number), one purchase, ledger spent 900 / reserved 0, evidence `unknown` then `confirmed`.** |
| Reconciliation | **Observed: reading the stored result by operation id resolved `unknown` to `confirmed` without executing anything.** |
| Operation id reuse | **Observed: the same id with different arguments was rejected (409).** |
| Assumptions | The service stores the id and the result atomically with the effect. In the lab this is one in-memory critical section. |
| Not tested | A service crash between the effect and the stored result; expiry of stored ids; services that do not implement the contract (for those the invariant does not hold). |

## Other tested properties

| Property | Negative control (observed) | With the protection (observed) | Test |
|---|---|---|---|
| Resource restriction | Flag `resource_restriction` off: Bruno's record opened | Denied (`resource_not_in_task`) | `test_01` |
| Audience restriction | Flag `audience_check` off: a scheduling credential opened Ana's medical record | Rejected (`InvalidAudienceError`) | `test_02` |
| Freshness, per-action check | Flag `per_action_check` off: after the shift ended, the cached decision was reused and the read performed | Denied (`delegator_not_on_shift`) | `test_03` |
| Revocation | Flag `revocation_check` off: the credential still worked 3 s after revocation | Blocked after the window below; issuer refuses new credentials | `test_08` |
| Issuer unreachable (stale revocation list) | Flag `revocation_fail_closed` off: with the list older than the limit, the action was performed | Denied (`revocation_list_stale`, HTTP 503), recorded in the evidence; works again when the issuer is back | `test_14` |
| Policy engine unreachable | - (no switch) | Denied (`policy_engine_unavailable`), recorded in the evidence; works again when OPA is back | `test_14` |
| Evidence | - | Record complete; agent has no route to write it; agent-supplied identity fields ignored | `test_12` |
| Authorized is not desired | - | **Everything allowed it** (documented limit, not a protection) | `test_11` |

### Revocation window (measured)

The gateway learns about revocations by polling the issuer every 1.0 s
(`REVOCATION_POLL_SECONDS`). The test revokes a grant while the agent keeps
calling, at five different moments of the polling cycle, and measures the time
from the issuer accepting the revocation to the first denial at the gateway.

Run of 2026-12-08, this machine:

| Trial | First denial after | Actions still allowed after revocation |
|---|---|---|
| 1 | 0.962 s | 71 |
| 2 | 0.724 s | 59 |
| 3 | 0.505 s | 34 |
| 4 | 0.256 s | 23 |
| 5 | 0.048 s | 4 |

Minimum 0.048 s, maximum 0.962 s. By construction the window can reach the
polling interval plus processing time (about 1 s here). **It is not zero**:
actions were performed after the revocation in every trial. Revocation here
blocks new actions; it does not interrupt an action in flight and does not undo
any effect.

### When the gateway cannot know (fail closed)

**Issuer unreachable.** The revocation list is only as good as its last
successful read. The gateway records when that was. If the list is older than
`REVOCATION_MAX_STALENESS_SECONDS` (3.0 s here: three polling intervals), the
gateway denies every tool call with reason `revocation_list_stale` and writes
the decision, the reason, the age of the list and the limit to the evidence log.

| | |
|---|---|
| Status | **Tested** |
| Test | `test_14_dependency_outage.py` |
| How the outage is produced | The issuer container is frozen with `docker compose pause`: the process keeps its memory but answers nothing, so the gateway's reads time out. It is a real outage seen from the gateway, not a switch inside the gateway. The test resumes the container and waits until the gateway has read the issuer again before the next test starts. |
| Negative control | Gateway flag `revocation_fail_closed` off, action attempted 4.5 s after the freeze. **Observed: the action was performed with a list older than the limit** (the previous behaviour: fail open). |
| With the protection | **Observed: denied, HTTP 503, `revocation_list_stale`, nothing reached the service, evidence record with age > 3.0 s. After the issuer was resumed, the same credential worked again.** |
| Cost | Availability. While the issuer is unreachable for more than the limit, no agent action passes. The window in which a revocation can go unheard is bounded by the limit, not removed. |
| Not tested | A slow issuer, a partitioned network, an issuer that answers with wrong or old content, limits other than 3.0 s. |

**Policy engine unreachable.** With the OPA container frozen the same way,
**observed: the gateway denied (`policy_engine_unavailable`), nothing reached
the service, the evidence record says the policy was unavailable, and the same
call worked again after OPA was resumed.** Status: **Tested**, block only. There
is no switch that makes the gateway allow without a decision, so there is no
negative control.

### Baseline checks without a negative control

Always on; there is no flag. **Tested** (block only), in `test_13_baseline.py`:
a credential re-signed with another key is rejected; an unsigned credential is
rejected; an expired credential is rejected; the agent's credential opens no
admin, delegator or approver endpoint in any component.

## Demonstrated, not asserted

`python scripts/lab.py demo` was run on 2026-12-08 and printed: the legitimate
read allowed; the read of another patient denied; the send without approval
denied; the wider sub-agent credential refused; the direct call rejected.

## Implemented, not tested

- Denial when OPA answers but returns no decision (malformed or missing result).
- A service answering with a 5xx error is treated as `unknown`.
- Reconciliation of an operation that the service never saw (resolved to `not_performed`).
- Evidence records for approval requests made with an invalid credential.

## Continuous integration: run once

- `.github/workflows/ci.yml`: on every push and pull request, a GitHub Actions
  job installs the test dependencies and runs `python scripts/lab.py up`,
  `test` and `down`, with the actions pinned by commit.
- First execution: 2026-12-08, on a GitHub-hosted `ubuntu-24.04` runner, for
  the initial commit. Result: `opa test` `PASS: 13/13`; pytest
  `46 passed in 38.19s`. This is a second configuration besides the local
  Windows + Docker Desktop run described above. One passing run is one
  observation, not a stability claim.

## Implemented, not run

- `make up`, `make test`, `make demo`, `make down` (thin wrappers; `make` was
  not available on the machine of the run).

## Out of scope

See [THREAT-MODEL.md](THREAT-MODEL.md): compromised infrastructure, attestation,
intent, side channels, key management, transport security, human factors.
