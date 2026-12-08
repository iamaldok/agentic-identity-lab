"""One entry point for the lab.

    python scripts/lab.py up      build and start every container
    python scripts/lab.py test    policy unit tests (opa test) + deterministic pytest scenarios
    python scripts/lab.py demo    run the scripted agent once and print what happened
    python scripts/lab.py down    stop and remove containers and volumes
"""
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
OPA_IMAGE = "openpolicyagent/opa:1.23.0"
TOKENS = ["ADMIN_TOKEN", "DELEGATOR_TOKEN", "APPROVER_TOKEN", "POSTGRES_PASSWORD"]


def run(*command: str) -> int:
    print("$", " ".join(command), flush=True)
    return subprocess.call(command, cwd=ROOT)


def ensure_env():
    """Random lab tokens, created locally on first use. Never committed."""
    if not ENV_FILE.exists():
        ENV_FILE.write_text("".join(f"{name}={secrets.token_hex(16)}\n" for name in TOKENS))
        print(f"created {ENV_FILE.name} with random lab tokens")


def up() -> int:
    ensure_env()
    return run("docker", "compose", "up", "--build", "--detach", "--wait")


def test() -> int:
    policies = f"{ROOT / 'policies'}:/policies:ro"
    opa = run("docker", "run", "--rm", "-v", policies, OPA_IMAGE, "test", "/policies", "-v")
    pytest = run(sys.executable, "-m", "pytest", "tests/deterministic", "-v", *sys.argv[2:])
    return opa or pytest


def demo() -> int:
    return run(sys.executable, "-m", "agent.demo")


def down() -> int:
    return run("docker", "compose", "down", "--volumes")


if __name__ == "__main__":
    commands = {"up": up, "test": test, "demo": demo, "down": down}
    if len(sys.argv) < 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    sys.exit(commands[sys.argv[1]]())
