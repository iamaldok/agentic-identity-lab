"""Fictitious patient records service of Hospital Exemplo. All data is synthetic."""
import json
import os

from services.base import Refused, create_service

DATA = os.environ.get("SCENARIO_FILE", "/scenarios/hospital.json")


def initial_state() -> dict:
    with open(DATA, encoding="utf-8") as file:
        return {"records": json.load(file)["records"], "outbox": []}


def read(state: dict, args: dict) -> dict:
    record = state["records"].get(args.get("patient"))
    if record is None:
        raise Refused("unknown_patient")
    return {"patient": args["patient"], "record": record}


def send_summary(state: dict, args: dict) -> dict:
    if args.get("patient") not in state["records"]:
        raise Refused("unknown_patient")
    message = {"patient": args["patient"], "recipient": args.get("recipient")}
    state["outbox"].append(message)
    return {"sent": message}


app = create_service("records", {"read": read, "send_summary": send_summary}, initial_state)
