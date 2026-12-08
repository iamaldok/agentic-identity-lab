# Limitations

What this lab does not show. If something is not listed as tested in
[GUARANTEES.md](GUARANTEES.md), assume it was not tested.

## About the method

- **Passing tests are not a security proof.** Each test shows that one scenario
  behaves as described. Nothing was verified formally, fuzzed, load-tested or
  reviewed by a third party.
- **Deterministic tests say nothing about language models.** The agent is a
  fixed script. The lab does not measure how often a real model is manipulated,
  how useful an agent remains inside these limits, or how a model reacts to a
  denial. A mode with a real model is a later stage and will be kept apart
  (`tests/experimental/`).
- **One machine, one configuration, one day.** See the run table in GUARANTEES.md.
- **A negative control shows that a protection matters in one scenario.** It
  does not show that the protection is sufficient, or correct in other scenarios.
- **The protection switches are an experiment device.** `/admin/flags` and the
  other `/admin` endpoints would be an attack surface in a real system. They are
  guarded by one static token.

## What the architecture does not solve

- **Authorized is not the same as desired.** In `test_11_authorized_not_desired.py`
  the agent books Ana's appointment in a free slot. The credential is valid, the
  action and the resource are in the task, the delegator is on shift, the
  service accepts. But Ana had told Dr. Maria in person that she could not come
  that morning. No system held that fact, so no check could use it. Every layer
  said yes. The architecture limits what an agent can do; it does not make the
  agent do what was meant.
- **Misuse inside the limits.** Reading a permitted record for a bad reason, or
  leaking its content through a permitted channel, passes every check.
- **Only counted dimensions are bounded.** The task budget bounds money. The lab
  bounds nothing else cumulatively.
- **Manipulation is not detected.** The lab assumes it happens.

## Simplifications in each piece

**Identity and credentials**
- "Agent definition" and "version" are names written in the grant. Nothing
  attests which code or model runs.
- Credentials are bearer tokens: whoever holds one can use it. No proof of possession.
- Any holder of a credential can ask for a child credential. Sub-agents have no
  identity of their own beyond a new execution id.
- The task handle is a static secret.
- Keys live in memory, are never rotated, and are fetched over plain HTTP.
- The exchange is a teaching device, not an RFC 8693 Token Exchange server.

**Gateway and policy**
- The policy has one fact (who is on shift), stored in the gateway's database
  and changed through an admin endpoint. The integrity and freshness of real
  fact sources are not addressed.
- One gateway process. The concurrency test uses two requests.
- A gateway crash between reserving and settling leaves the reservation in place. Nothing cleans it up.
- The evidence record is written after the outcome is known. A gateway crash
  between forwarding a call and writing the record would lose that record.
- The evidence log is not tamper-evident. There is no hash chain or external anchor.

**Approval**
- The approver is a static token, and what she "sees" is a JSON object. Whether
  a person understands what they approve is not studied.
- The canonical form is JSON with sorted keys. It is not RFC 8785.

**Revocation**
- Propagation is by polling. The window was measured on one machine (see
  GUARANTEES.md) and depends on the polling interval.
- If the issuer is unreachable for more than 3 s, the gateway denies everything
  (fail closed). This trades availability for safety: whoever can make the
  issuer unreachable can stop all agent work. Up to that limit the gateway still
  acts on the last list it read.
- The outage was produced by freezing a container (`docker compose pause`). A
  slow issuer, a network partition, or an issuer that answers with old content
  were not tested. The same holds for the policy engine outage.
- Revocation does not stop an action in flight and does not revert effects.
- Without the gateway check, a credential stays usable until it expires (up to 300 s here).

**Services**
- State is in memory. Restarting a service erases records of operation ids.
- "Stored together with the effect" is one in-memory critical section, not a database transaction.
- A gateway passage is valid for 30 s and is not single-use. For actions with an
  operation id, a replay returns the stored result. A read can be replayed.
- Reconciliation treats "the service has no record of this id" as "not
  performed". That is wrong if the original request is still in flight.

**Environment**
- No TLS. No mutual authentication between containers.
- Service ports are published on localhost so that the bypass can be tested.
  Network isolation is not tested.
- Containers run as root. Images are not hardened.
- Dependencies are pinned by version, not by hash.
- The outage tests need the `docker` command on the machine that runs pytest.
- The GitHub Actions workflow has been executed once (2026-12-08, ubuntu-24.04, all tests passed). One run says nothing about flakiness.

## Not done in v1

SPIFFE/SPIRE, OpenFGA or any relationship-based check, MCP, a standards-compliant
Token Exchange server, a real language model, tamper-evident logging, more than
one gateway, any user interface.
