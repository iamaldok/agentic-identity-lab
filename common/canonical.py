"""Canonical representation and hash of an action.

Two parties that hash the same action must get the same bytes, so the JSON is
serialized with sorted keys and no optional whitespace. This is enough for the
lab's data (strings, integers, lists, objects). It is not RFC 8785: floats and
Unicode normalization are not handled.
"""
import hashlib
import json


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(obj) -> str:
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()
