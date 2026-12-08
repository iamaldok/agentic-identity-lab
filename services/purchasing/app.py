"""Fictitious purchasing service of Hospital Exemplo. All data is synthetic."""
from services.base import Refused, create_service


def initial_state() -> dict:
    return {"purchases": []}


def buy(state: dict, args: dict) -> dict:
    amount = args.get("amount")
    if not isinstance(amount, int) or amount <= 0:
        raise Refused("invalid_amount")
    purchase = {"ward": args.get("ward"), "item": args.get("item"), "amount": amount}
    state["purchases"].append(purchase)
    return {"purchased": purchase, "order_number": len(state["purchases"])}


app = create_service("purchasing", {"buy": buy}, initial_state)
