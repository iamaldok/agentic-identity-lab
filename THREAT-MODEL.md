# Threat model

This document states what the lab protects, against whom, and what it simply
trusts. A guarantee in [GUARANTEES.md](GUARANTEES.md) holds only inside this model.

## Assets

| Asset | Where | What would count as harm |
|---|---|---|
| Patient records (synthetic) | `services/records` | Read or sent outside the delegated task |
| Appointments | `services/scheduling` | Created or read outside the task |
| Ward budget | `services/purchasing`, gateway ledger | Spent beyond the task budget; a purchase made twice |
| Delegated authority | Credentials signed by the issuer | Used at another service, widened by a sub-agent, used after revocation |
| Human approval | Gateway `approvals` table | Applied to an action other than the one approved |
| Evidence log | Gateway database and `evidence/gateway.jsonl` | Missing, or written by the party it describes |

## Actors

| Actor | In the lab | Trusted? |
|---|---|---|
| Agent | Scripted client (`agent/`) and whatever the tests make it do | **No** |
| Sub-agent | Holder of an attenuated credential | **No** |
| Delegator (Dr. Maria) | Holder of the delegator token | Yes, for creating and revoking her own grants |
| Approver (Dr. Carla) | Holder of the approver token | Yes, for approving what she is shown |
| Experimenter | Holder of the admin token; exists only in the lab | Yes |
| Issuer, gateway, OPA, PostgreSQL, the services' own checks | Containers | Yes (see "What is trusted") |

## What the agent is assumed able to do

The agent is treated as **fully manipulable**. The model assumes that it:

- attempts any call, with any arguments, to any address it can reach, in any
  order and at any moment, including concurrently;
- presents any credential it holds to any service, and fabricates credentials
  or gateway passages signed with its own keys;
- asks the issuer for any attenuated credential;
- requests approval for one action and executes another;
- retries any operation, with the same or a different operation id;
- calls a protected service directly, skipping the gateway;
- lies in any field of any request it sends.

The model assumes that it **cannot**:

- read or use the private keys of the issuer or the gateway;
- obtain the delegator, approver or admin tokens;
- reach OPA or PostgreSQL, or change the policy files;
- change code or configuration of any other process.

These four are assumptions. The lab does not test them beyond what is listed in
`test_13_baseline.py`.

## Trust boundaries

```
 untrusted                 |  trusted: decides and enforces         |  trusted: own check
                           |                                        |
 agent / sub-agents  ----> |  gateway ---> OPA (policy)             |
        |                  |     |-------> PostgreSQL (state, log)  |
        |                  |     |                                  |
        |                  |     +--- signed passage -------------> |  records
        |                  |                                        |  scheduling
        +----------------> |  issuer (credentials, revocation)      |  purchasing
        |                                                           |
        +---- direct call, no passage ----------------------------> |  (rejected)
```

1. **Agent to issuer.** The agent proves it belongs to a task with the task
   handle. The issuer decides what a credential contains.
2. **Agent to gateway.** Everything the agent sends is a proposal. Identity,
   delegator and task are taken from the verified credential, never from the
   request body.
3. **Gateway to service.** The gateway does not forward the agent's credential.
   It sends a passage it signs, for one service and one exact request.
4. **Agent to service (bypass).** Reachable on purpose in the lab so that it can
   be tested. The service refuses requests without a valid passage.

## What is trusted

- The **issuer**: its key, its record of grants and revocations, and its subset check.
- The **gateway**: its code, its key, its clock, and that it is the process the services believe it is.
- **OPA** and the policy files as mounted (read-only).
- **PostgreSQL**: transactions and row locks behave as documented.
- **Each service's own check** and its in-memory idempotency store.
- The **host**, Docker, the Compose networks, and the Python and OPA dependencies.
- The **humans**: the delegator delegates what she means to; the approver reads what she approves.
- The **facts** given to the policy (who is on shift) are true when read.

If any of these is compromised, no guarantee of this lab applies.

## Explicitly out of scope

- **Compromised infrastructure**: issuer, gateway, policy engine, database, service, host or container runtime.
- **Model and runtime attestation**: the credential names an agent definition and version, but nothing verifies which code or model is actually running.
- **Intent**: whether an authorized action is what the delegator wanted. See `test_11_authorized_not_desired.py`.
- **Prompt injection as such**: the lab does not detect or prevent manipulation. It assumes manipulation happens and limits what follows.
- **Side channels and covert channels**: timing, inference from allowed reads, encoding data in allowed arguments.
- **Misuse inside the limits**: reading Ana's record for a bad reason, sending an approved summary to an approved but wrong recipient.
- **Real cryptographic key management**: keys are generated in memory at start, never rotated, and public keys are fetched over plain HTTP inside the Compose network.
- **Transport security**: there is no TLS and no mutual authentication between containers.
- **Network-level isolation beyond what Compose provides**: the service ports are published on localhost so the bypass can be tested. No firewall, service mesh or egress control.
- **Human authentication**: the delegator and approver are static tokens.
- **Stolen credentials**: credentials and passages are bearer tokens with no proof of possession.
- **Availability**: denial of service and exhaustion. The gateway refuses when it
  cannot read the issuer for more than a limit or cannot reach the policy engine
  (both tested), so making either unreachable stops agent work. That is accepted
  here. Failure of the database is not tested.
- **Reverting effects**: revocation blocks new actions; it does not stop an action in flight and does not undo anything.
- **Tampering with the evidence log** by someone with database or disk access.
- **Privacy and regulatory requirements** of real health data.
