# Experimental mode (not part of v1)

This folder is intentionally empty.

A later stage of the lab may replace the scripted agent with a real language
model, to study behaviour and usefulness. That stage is **out of scope for
v1**: nothing here calls a model, and no such run has been made.

Rules for when it exists:

- It will never be mixed with `tests/deterministic/`. Different folder,
  different command, different report.
- Its results will be observations about one model, one prompt and one date.
  They will not be guarantees.
- The deterministic tests say nothing about how a model behaves, and the
  experimental runs will say nothing about the invariants of the
  infrastructure.
