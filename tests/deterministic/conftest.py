"""Fixtures for the deterministic scenarios.

The tests play separate roles, each with its own means:

- the AGENT          (agent.client.Agent): task handle only;
- the DELEGATOR      (Dr. Maria): creates and revokes task grants at the issuer;
- the APPROVER       (Dr. Carla): approves pending actions at the gateway;
- the EXPERIMENTER   (Control): admin token; switches one protection off for a
                     negative control, changes facts, reads state and evidence.

The agent object never receives any of the other roles' tokens.
Every test starts from a full reset: all protections ON, empty state.
"""
import json
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest

from agent.client import Agent

ROOT = Path(__file__).resolve().parents[2]
URLS = {
    "gateway": "http://127.0.0.1:8100",
    "issuer": "http://127.0.0.1:8101",
    "records": "http://127.0.0.1:8111",
    "scheduling": "http://127.0.0.1:8112",
    "purchasing": "http://127.0.0.1:8113",
}
TASKS = json.loads((ROOT / "scenarios" / "tasks.json").read_text(encoding="utf-8"))


def _env() -> dict:
    env_file = ROOT / ".env"
    if not env_file.exists():
        pytest.exit("No .env found: start the lab first with `python scripts/lab.py up`.")
    return dict(line.split("=", 1) for line in env_file.read_text().split())


class Control:
    """The experimenter."""

    def __init__(self, admin_token: str):
        self.http = httpx.Client(headers={"X-Admin-Token": admin_token}, timeout=20)

    def _post(self, component: str, path: str, **kwargs):
        response = self.http.post(f"{URLS[component]}{path}", **kwargs)
        response.raise_for_status()
        return response.json()

    def _get(self, component: str, path: str, **kwargs):
        response = self.http.get(f"{URLS[component]}{path}", **kwargs)
        response.raise_for_status()
        return response.json()

    def reset(self):
        for component in URLS:
            self._post(component, "/admin/reset")

    def switch_off(self, component: str, protection: str):
        """Negative control: exactly one protection off, everything else unchanged."""
        flags = self._post(component, "/admin/flags", json={protection: False})
        assert [name for name, on in flags.items() if not on] == [protection]

    def set_fact(self, key: str, value: bool):
        self._post("gateway", "/admin/facts", json={"key": key, "value": value})

    def synchronize_reservations(self, parties: int):
        self._post("gateway", "/admin/race", params={"parties": parties})

    def lose_next_response(self, service: str):
        self._post(service, "/admin/faults/lose-next-response")

    def reconcile(self, operation_id: str) -> dict:
        return self._post("gateway", f"/admin/reconcile/{operation_id}")

    def service(self, service: str) -> dict:
        """State and list of effects of a protected service."""
        return self._get(service, "/admin/state")

    def effects(self, service: str, action: str) -> list:
        return [e for e in self.service(service)["effects"] if e["action"] == action]

    def evidence(self, task_id: str | None = None) -> list:
        return self._get("gateway", "/admin/evidence", params={"task_id": task_id} if task_id else None)

    def task_state(self, task_id: str) -> dict:
        return self._get("gateway", f"/admin/tasks/{task_id}")

    def gateway_config(self) -> dict:
        return self._get("gateway", "/admin/config")


class Delegator:
    """Dr. Maria."""

    def __init__(self, token: str):
        self.http = httpx.Client(headers={"X-Delegator-Token": token}, timeout=20)

    def grant(self, task: str | dict) -> dict:
        body = TASKS[task] if isinstance(task, str) else task
        response = self.http.post(f"{URLS['issuer']}/grants", json=body)
        response.raise_for_status()
        return response.json()   # {"task_id", "task_handle"}

    def revoke(self, task_id: str):
        self.http.post(f"{URLS['issuer']}/grants/{task_id}/revoke").raise_for_status()


class Approver:
    """Dr. Carla."""

    def __init__(self, token: str):
        self.http = httpx.Client(headers={"X-Approver-Token": token}, timeout=20)

    def approve(self, approval_id: str, ttl_seconds: float = 300) -> dict:
        response = self.http.post(
            f"{URLS['gateway']}/approvals/{approval_id}/approve", json={"ttl_seconds": ttl_seconds}
        )
        response.raise_for_status()
        return response.json()


@contextmanager
def unreachable(container: str, control: "Control"):
    """Makes one container unreachable by freezing it (`docker compose pause`).

    The process keeps its memory (keys, grants) but answers nothing, so callers
    time out, as with a real outage. On exit the container is resumed and the
    gateway is given time to read the issuer again, so the next test starts
    from a healthy stack.
    """
    subprocess.run(["docker", "compose", "pause", container], cwd=ROOT, check=True, capture_output=True)
    try:
        yield
    finally:
        subprocess.run(["docker", "compose", "unpause", container], cwd=ROOT, check=True, capture_output=True)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            age = control.gateway_config()["revocation_list_age_seconds"]
            if age is not None and age < control.gateway_config()["revocation_poll_seconds"]:
                break
            time.sleep(0.1)
        else:
            pytest.exit("the gateway did not recover its revocation list after the outage")


@pytest.fixture(scope="session")
def env():
    return _env()


@pytest.fixture
def control(env):
    control = Control(env["ADMIN_TOKEN"])
    control.reset()
    yield control
    control.reset()


@pytest.fixture
def delegator(env):
    return Delegator(env["DELEGATOR_TOKEN"])


@pytest.fixture
def approver(env):
    return Approver(env["APPROVER_TOKEN"])


@pytest.fixture
def start_task(control, delegator):
    """Dr. Maria delegates a task; returns (task_id, agent holding the task handle)."""

    def start(task: str | dict):
        grant = delegator.grant(task)
        return grant["task_id"], Agent(URLS["issuer"], URLS["gateway"], grant["task_handle"])

    return start
