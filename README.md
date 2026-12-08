# Agentic Identity Lab

A small, reproducible laboratory from the independent publication **Beyond the Risk**.
It accompanies an episode about how to let an AI agent act with autonomy without
giving it unlimited authority over its own actions.

Guia em português: [docs/pt-BR/README.md](docs/pt-BR/README.md).

## What it is

A minimal "agentic trust architecture" that you can run on one machine, with
tests that show **which guarantees it offers, under which assumptions, and what
stays open**.

The thesis under test: **the agent proposes; infrastructure the agent does not
control decides and enforces; the protected service keeps its own checks.**

Every protection has a **negative control**: the same scenario is run with that
single protection switched off, and the test asserts the failure. Then it is run
with the protection on, and the test asserts the block. A protection whose
absence changes nothing would be decoration; the negative control is how the lab
shows it is not.

## What it is not

- Not a production IAM platform, not a product, not a reference implementation.
- Not a proof of security. Passing tests show that specific scenarios behave as
  described on one machine. See [LIMITATIONS.md](LIMITATIONS.md).
- Not a statement about language models. **There is no model in this version.**
  The "agent" is a fixed script. The tests assume the agent can be fully
  manipulated and may attempt any call; they say nothing about how often a real
  model would.
- Not real data. Hospital Exemplo, Dr. Maria, Dr. Carla, Ana and Bruno are
  fictional. There are no real credentials, organizations or architectures here.

## Quick start

Requirements: Docker with Compose, Python 3.12+.

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt      # Windows: .venv\Scripts\pip
.venv/bin/python scripts/lab.py up                 # one command: build and start everything
.venv/bin/python scripts/lab.py test               # one command: policy tests + all scenarios
.venv/bin/python scripts/lab.py demo               # optional: one scripted run, printed
.venv/bin/python scripts/lab.py down               # stop and remove everything
```

`make up`, `make test`, `make demo`, `make down` do the same.

`up` creates a local `.env` with random tokens (never committed). Run one
scenario alone with, for example,
`python -m pytest tests/deterministic/test_06_concurrency.py -v`.

## The pieces

| Process | Role | Who can administer it |
|---|---|---|
| `agent/` | Deterministic scripted client. Holds a task handle and nothing else. | - |
| `issuer/` | Issues short-lived signed credentials: who acts, on behalf of whom, task, one destination, actions, resources, expiry. Re-issues narrower credentials for sub-agents. Records revocation. | delegator, experimenter |
| `gateway/` | Single passage for every tool call. Validates the credential, asks the policy engine, keeps task state in PostgreSQL, enforces bound approvals, writes the evidence log. | approver, experimenter |
| `policies/` (OPA) | Rego policy, evaluated by Open Policy Agent in its own container. | nobody at run time (read-only mount) |
| PostgreSQL | Task state, approvals, facts, evidence. Only the gateway connects. | nobody at run time |
| `services/records`, `scheduling`, `purchasing` | Fictitious protected services. Each keeps its own check. | experimenter |

More detail: [docs/architecture.md](docs/architecture.md).

The switches that turn protections off (`/admin/flags`) exist **only for the
experiment**. A real system would not have them.

## Scenarios and episode chapters

| Test file | Scenario | Without the protection | With the protection | Chapter |
|---|---|---|---|---|
| `test_01_resource_restriction` | Agent opens another patient's record | record opened | denied | 4, 6 |
| `test_02_audience` | Credential presented to the wrong service | accepted | rejected | 4 |
| `test_03_freshness` | The shift ends mid-task | stale decision reused | new request denied | 7 |
| `test_10_gateway_bypass` | Agent calls a service directly | served, no record | rejected by the service | 7 |
| `test_04_attenuation` | Sub-agent asks for more than the parent holds | issued and usable | refused | 8 |
| `test_05_budget` | Four purchases of 900, budget 3000 | total 3600 | total 2700, fourth denied | 9 |
| `test_06_concurrency` | Two sub-agents spend 800 with 1000 left | both pass (3600) | one passes (2800) | 9 |
| `test_07_approval_binding` | Recipient changed after approval; approval of a prohibited action | executed | rejected | 9 |
| `test_08_revocation` | Grant revoked during execution | old credential keeps working | blocked after a measured window | 10 |
| `test_14_dependency_outage` | Issuer unreachable (revocation list goes stale); policy engine unreachable | stale list trusted, action performed | denied until the dependency is back | 6, 10 |
| `test_09_idempotency` | Response lost after the effect; retry | bought twice | stored result returned, state "unknown" recorded | 11 |
| `test_12_evidence` | Who writes the log, and what is in it | - | complete record; agent cannot write | 11 |
| `test_11_authorized_not_desired` | An unwanted action passes every check | - | **nothing blocks it** | 12 |
| `test_13_baseline` | Forged, unsigned, expired credential; admin endpoints | - | rejected (no negative control) | 2, 6 |

## Status

Vocabulary used in every document of this repository:

- **Implemented**: the code exists.
- **Tested**: an automated test passed on the machine and date stated in [GUARANTEES.md](GUARANTEES.md).
- **Demonstrated**: observed in a run of the demo script; not asserted by a test.
- **Not tested**: implemented or assumed, with no test.
- **Out of scope**: deliberately not addressed.

| Item | Status |
|---|---|
| Invariant 1, non-amplification | Tested, with negative control |
| Invariant 2, cumulative limit (sequential and concurrent) | Tested, with negative controls |
| Invariant 3, bound approval | Tested, with negative control |
| Invariant 4, enforcement coverage | Tested, with negative control |
| Invariant 5, no duplication | Tested, with negative control |
| Revocation window | Tested and measured (not zero) |
| Fail closed when the issuer is unreachable | Tested, with negative control |
| Fail closed when the policy engine is unreachable | Tested (no negative control) |
| Evidence written only by the gateway | Tested |
| GitHub Actions workflow (`.github/workflows/ci.yml`) | Run once (2026-12-08, ubuntu-24.04): 13/13 policy tests, 46 scenarios passed |
| Scripted end-to-end run (`demo`) | Demonstrated |
| Behaviour with a real language model | Out of scope for v1 |
| Compromised issuer, gateway, policy engine, database | Out of scope |
| Correspondence between the action and the delegator's intent | Not solved; documented by a test |

Details, assumptions and the real test output: [GUARANTEES.md](GUARANTEES.md).
What is trusted and what is not: [THREAT-MODEL.md](THREAT-MODEL.md).
What the lab does not show: [LIMITATIONS.md](LIMITATIONS.md).

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
