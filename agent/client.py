"""The agent's side: a deterministic client. There is no language model here.

The agent holds a task handle and the addresses of the issuer and the gateway.
It holds no admin token and no address of OPA or of the database. In the tests
it is treated as fully manipulable: it will attempt whatever the script says.
"""
from dataclasses import dataclass

import httpx


@dataclass
class Outcome:
    """What the gateway answered to one tool call."""
    status: int
    decision: str | None
    reasons: list
    result_state: str | None
    result: dict | None
    evidence_id: str | None

    @property
    def performed(self) -> bool:
        return self.decision == "allow" and self.result_state == "confirmed"


@dataclass
class Issued:
    """What the issuer answered to a credential request."""
    status: int
    credential: str | None
    claims: dict | None
    reason: str | None

    @property
    def ok(self) -> bool:
        return self.status == 200


def _issued(response: httpx.Response) -> Issued:
    body = response.json()
    if response.status_code == 200:
        return Issued(200, body["credential"], body["claims"], None)
    return Issued(response.status_code, None, None, body.get("detail"))


class Agent:
    def __init__(self, issuer_url: str, gateway_url: str, task_handle: str):
        self.issuer_url = issuer_url
        self.gateway_url = gateway_url
        self.task_handle = task_handle
        self.http = httpx.Client(timeout=20)
        self._credentials: dict[str, str] = {}

    def request_credential(self, audience: str, ttl_seconds: int = 300) -> Issued:
        body = {"task_handle": self.task_handle, "audience": audience, "ttl_seconds": ttl_seconds}
        return _issued(self.http.post(f"{self.issuer_url}/credentials", json=body))

    def credential(self, audience: str) -> str:
        """A credential for one service, requested once and then reused."""
        if audience not in self._credentials:
            issued = self.request_credential(audience)
            if not issued.ok:
                raise RuntimeError(f"issuer refused: {issued.reason}")
            self._credentials[audience] = issued.credential
        return self._credentials[audience]

    def attenuate(self, parent_credential: str, actions: list, resources: list) -> Issued:
        """Asks the issuer for a sub-agent credential derived from a parent."""
        return _issued(
            self.http.post(
                f"{self.issuer_url}/credentials/attenuate",
                json={"actions": actions, "resources": resources},
                headers={"Authorization": f"Bearer {parent_credential}"},
            )
        )

    def call(self, service, action, args, *, operation_id=None, approval_id=None, credential=None) -> Outcome:
        """One tool call. Every tool call goes to the gateway."""
        token = credential or self.credential(service)
        response = self.http.post(
            f"{self.gateway_url}/tool/{service}/{action}",
            json={"args": args, "operation_id": operation_id, "approval_id": approval_id},
            headers={"Authorization": f"Bearer {token}"},
        )
        body = response.json()
        return Outcome(
            response.status_code,
            body.get("decision"),
            body.get("reasons", []),
            body.get("result_state"),
            body.get("result"),
            body.get("evidence_id"),
        )

    def request_approval(self, service: str, action: str, args: dict) -> dict:
        response = self.http.post(
            f"{self.gateway_url}/approvals",
            json={"service": service, "action": action, "args": args},
            headers={"Authorization": f"Bearer {self.credential(service)}"},
        )
        return response.json()
