"""Experiment controls shared by every component.

The protection flags exist ONLY so that each protection can be switched off for
its negative control. A real system would not ship these switches. They are
reachable only with the experimenter's admin token, which the agent never holds.
"""
import os
import secrets
import threading

from fastapi import Depends, FastAPI, HTTPException, Request


def require_token(env_name: str, header: str):
    """Dependency: the request must carry the token stored in env var `env_name`."""

    def dependency(request: Request):
        presented = request.headers.get(header, "")
        if not secrets.compare_digest(presented, os.environ[env_name]):
            raise HTTPException(403, "forbidden")

    return dependency


require_admin = require_token("ADMIN_TOKEN", "X-Admin-Token")


class Flags:
    """Protection switches. Every flag defaults to True (protection on)."""

    def __init__(self, **defaults: bool):
        self._defaults = dict(defaults)
        self._values = dict(defaults)
        self._lock = threading.Lock()

    def get(self, name: str) -> bool:
        return self._values[name]

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._values)

    def update(self, changes: dict):
        unknown = set(changes) - set(self._defaults)
        if unknown:
            raise HTTPException(400, f"unknown flags: {sorted(unknown)}")
        with self._lock:
            self._values.update({k: bool(v) for k, v in changes.items()})

    def reset(self):
        with self._lock:
            self._values = dict(self._defaults)


def install_admin(app: FastAPI, flags: Flags, on_reset):
    """Adds the experimenter-only endpoints: read/set flags and reset state."""

    @app.get("/admin/flags", dependencies=[Depends(require_admin)])
    def get_flags():
        return flags.snapshot()

    @app.post("/admin/flags", dependencies=[Depends(require_admin)])
    def set_flags(changes: dict[str, bool]):
        flags.update(changes)
        return flags.snapshot()

    @app.post("/admin/reset", dependencies=[Depends(require_admin)])
    def reset():
        flags.reset()
        on_reset()
        return {"reset": True}
