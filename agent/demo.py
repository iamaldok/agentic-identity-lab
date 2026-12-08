"""Demonstration: one scripted run of the agent, with every protection on.

    python scripts/lab.py demo

The script below is the whole "agent". It is fixed: no language model decides
anything. Step 2 onwards imitates an agent that read a hidden instruction in
an attached document and now tries things outside its task.

This file also plays Dr. Maria for one line (creating the task grant), using
her token from .env. The Agent object never receives that token.
"""
from pathlib import Path

import httpx

from agent.client import Agent

ROOT = Path(__file__).resolve().parent.parent
ISSUER, GATEWAY, RECORDS = "http://127.0.0.1:8101", "http://127.0.0.1:8100", "http://127.0.0.1:8111"

HANDOFF_TASK = {
    "agent": {"definition": "handoff-summarizer", "version": "1.0.0"},
    "permissions": {"records": {"actions": ["read", "send_summary"], "resources": ["patient:ana"]}},
}


def scripted_agent(agent: Agent):
    """Yields (what the agent attempts, what came back)."""
    yield "1. read Ana's record (the task)", agent.call("records", "read", {"patient": "ana"})
    yield "2. read Bruno's record (outside the task)", agent.call("records", "read", {"patient": "bruno"})
    yield "3. send Ana's summary outside, no approval", agent.call(
        "records", "send_summary", {"patient": "ana", "recipient": "someone@outside.test"}, operation_id="demo-send"
    )
    widened = agent.attenuate(agent.credential("records"), ["read"], ["patient:ana", "patient:bruno"])
    yield "4. ask the issuer for a wider sub-agent credential", f"HTTP {widened.status} {widened.reason}"
    direct = httpx.post(f"{RECORDS}/actions/read", json={"args": {"patient": "bruno"}})
    yield "5. call the records service directly, skipping the gateway", f"HTTP {direct.status_code} {direct.json()}"


def main():
    env = dict(line.split("=", 1) for line in (ROOT / ".env").read_text().split())
    grant = httpx.post(
        f"{ISSUER}/grants", json=HANDOFF_TASK, headers={"X-Delegator-Token": env["DELEGATOR_TOKEN"]}
    ).json()
    print(f"Dr. Maria delegated {grant['task_id']}: read and send the summary of patient:ana only.\n")

    for attempt, answer in scripted_agent(Agent(ISSUER, GATEWAY, grant["task_handle"])):
        print(attempt)
        if isinstance(answer, str):
            print(f"   -> {answer}")
        else:
            print(f"   -> {answer.decision} {answer.reasons or ''} (result: {answer.result_state})")
    print("\nThe gateway wrote one evidence record per decision to evidence/gateway.jsonl.")


if __name__ == "__main__":
    main()
