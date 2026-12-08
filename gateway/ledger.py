"""Task state: budget, reservations and operations.

Invariant: spent + reserved <= budget, for every task, also under concurrency.

A purchase first RESERVES its cost. The reservation becomes "spent" when the
service confirms, is released when the service refuses, and is KEPT when the
outcome is unknown (the money may have been spent).
"""
import threading

from gateway import db

# --- experiment hook -------------------------------------------------------
# Between reading the balance and writing the reservation, a request waits
# here until `parties` requests have arrived (or the timeout passes). With
# parties=2 this makes the interleaving of two concurrent requests
# deterministic. The hook is identical with the protection on and off.
_race = threading.Condition()
_race_parties = 1
_race_arrived = 0
RACE_TIMEOUT = 2.0


def set_race(parties: int):
    global _race_parties, _race_arrived
    with _race:
        _race_parties, _race_arrived = parties, 0
        _race.notify_all()


def _race_point():
    global _race_arrived
    with _race:
        _race_arrived += 1
        _race.notify_all()
        _race.wait_for(lambda: _race_arrived >= _race_parties, timeout=RACE_TIMEOUT)


# --- reservation -----------------------------------------------------------
def _reserve_atomic(task_id: str, cost: int) -> bool:
    """Protection on: read, check and write inside one transaction that holds
    a row lock. A concurrent request waits for the lock and then sees the
    balance that already includes this reservation."""
    with db.pool.connection() as conn, conn.transaction():
        row = conn.execute(
            "SELECT budget, spent, reserved FROM tasks WHERE task_id = %s FOR UPDATE", (task_id,)
        ).fetchone()
        _race_point()
        if row["spent"] + row["reserved"] + cost > row["budget"]:
            return False
        conn.execute("UPDATE tasks SET reserved = reserved + %s WHERE task_id = %s", (cost, task_id))
        return True


def _reserve_naive(task_id: str, cost: int) -> bool:
    """Negative control: read, then check, then write, with no lock. Two
    concurrent requests both read the same balance and both pass."""
    row = db.one("SELECT budget, spent, reserved FROM tasks WHERE task_id = %s", (task_id,))
    _race_point()
    if row["spent"] + row["reserved"] + cost > row["budget"]:
        return False
    db.execute("UPDATE tasks SET reserved = %s WHERE task_id = %s", (row["reserved"] + cost, task_id))
    return True


def begin(operation_id, task_id, budget, service, action_hash, cost, budget_check, atomic) -> str:
    """Registers the operation and reserves its cost. Returns "ok" or a denial reason."""
    existing = db.one("SELECT action_hash, state FROM operations WHERE operation_id = %s", (operation_id,))
    if existing:
        if existing["action_hash"] != action_hash:
            return "operation_id_reused_for_different_action"
        if existing["state"] != "not_performed":
            return "ok"   # a retry: the cost is already reserved or spent

    reserved_cost = 0
    if cost > 0 and budget_check:
        if budget is None:
            return "task_has_no_budget"
        db.execute(
            "INSERT INTO tasks (task_id, budget) VALUES (%s, %s) ON CONFLICT DO NOTHING", (task_id, budget)
        )
        reserve = _reserve_atomic if atomic else _reserve_naive
        if not reserve(task_id, cost):
            return "task_budget_exceeded"
        reserved_cost = cost

    db.execute(
        """INSERT INTO operations (operation_id, task_id, service, action_hash, cost, state)
           VALUES (%s, %s, %s, %s, %s, 'reserved')
           ON CONFLICT (operation_id) DO UPDATE SET cost = EXCLUDED.cost, state = 'reserved'""",
        (operation_id, task_id, service, action_hash, reserved_cost),
    )
    return "ok"


def finish(operation_id: str, state: str, result):
    """Records the outcome and settles the reservation exactly once."""
    with db.pool.connection() as conn, conn.transaction():
        op = conn.execute(
            "SELECT task_id, cost, state FROM operations WHERE operation_id = %s FOR UPDATE", (operation_id,)
        ).fetchone()
        if op is None or op["state"] == "confirmed":
            return   # already settled; a replayed confirmation changes nothing
        if state == "confirmed":
            conn.execute(
                "UPDATE tasks SET reserved = reserved - %s, spent = spent + %s WHERE task_id = %s",
                (op["cost"], op["cost"], op["task_id"]),
            )
        elif state == "not_performed":
            conn.execute(
                "UPDATE tasks SET reserved = reserved - %s WHERE task_id = %s", (op["cost"], op["task_id"])
            )
        # state == "unknown": the reservation stays until reconciliation.
        conn.execute(
            "UPDATE operations SET state = %s, result = %s WHERE operation_id = %s",
            (state, db.Jsonb(result) if result is not None else None, operation_id),
        )


def task_state(task_id: str) -> dict | None:
    return db.one("SELECT task_id, budget, spent, reserved FROM tasks WHERE task_id = %s", (task_id,))


def operation(operation_id: str) -> dict | None:
    return db.one("SELECT * FROM operations WHERE operation_id = %s", (operation_id,))
