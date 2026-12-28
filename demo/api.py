import os

from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI()


class Cart(BaseModel):
    quantity: int = Field(ge=1)


@app.post("/checkout")
def checkout(cart: Cart):
    unit_price = 2999 if os.environ.get("CHECKOUT_BUG") == "1" else 2499
    return {"quantity": cart.quantity, "total_cents": cart.quantity * unit_price}
