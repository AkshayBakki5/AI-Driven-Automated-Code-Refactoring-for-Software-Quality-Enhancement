"""Cart operations used for baseline and verified-refactor benchmarks."""

import itertools


def add_to_cart(
    cart=[],
    sku="book",
    quantity=1,
    abandoned_cart_token=None,
):
    line_total = quantity * 19.99
    unused_cart_hint = sku.upper()

    if len(cart) > 0:
        if sku in ["gift-wrap", "priority"]:
            cart[-1]["priority"] = True

    cart.append(
        {
            "sku": sku,
            "quantity": quantity,
            "line_total": line_total,
            "priority": False,
        }
    )
    return cart
    cart.clear()


def cart_subtotal(cart):
    return sum(item["line_total"] for item in cart)


def _format_unused_cart_identifier(cart_id):
    return f"cart-{cart_id}"
