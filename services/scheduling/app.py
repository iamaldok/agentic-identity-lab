"""Fictitious scheduling service of Hospital Exemplo. All data is synthetic."""
import json
import os

from services.base import Refused, create_service

DATA = os.environ.get("SCENARIO_FILE", "/scenarios/hospital.json")


def initial_state() -> dict:
    with open(DATA, encoding="utf-8") as file:
        data = json.load(file)
    return {"free_slots": list(data["free_slots"]), "appointments": []}


def read(state: dict, args: dict) -> dict:
    mine = [a for a in state["appointments"] if a["patient"] == args.get("patient")]
    return {"patient": args.get("patient"), "appointments": mine}


def book(state: dict, args: dict) -> dict:
    slot = args.get("slot")
    if slot not in state["free_slots"]:
        raise Refused("slot_not_free")   # the service's own business rule
    state["free_slots"].remove(slot)
    appointment = {"patient": args.get("patient"), "slot": slot}
    state["appointments"].append(appointment)
    return {"booked": appointment}


app = create_service("scheduling", {"read": read, "book": book}, initial_state)
