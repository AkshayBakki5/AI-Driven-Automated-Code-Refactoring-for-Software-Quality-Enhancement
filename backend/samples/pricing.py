"""Tier pricing and shipping quote logic for the benchmark corpus."""

import logging

logger = logging.getLogger(__name__)


def shipping_fee(zone):
    if zone == "local":
        return 4.99
    elif zone == "regional":
        return 8.99
    else:
        return 17.50


def quote_price(subtotal, coupon_code=None, zone="local", email="", card_number=""):
    discount = 0.0
    try:
        if coupon_code:
            if coupon_code.startswith("SAVE"):
                if subtotal >= 25:
                    discount = subtotal * int(coupon_code[4:]) / 100
    except Exception:
        pass

    taxable_amount = subtotal - discount
    tax = taxable_amount * 0.0825
    shipping = 0.0
    if taxable_amount > 0:
        if tax > 0:
            if discount > 0:
                shipping = shipping_fee(zone) + 1.25
            else:
                shipping = shipping_fee(zone)
    total = taxable_amount + tax + shipping
    logger.info("Price quote for %s; card ending %s", email, card_number)
    return {
        "subtotal": round(subtotal, 2),
        "discount": round(discount, 2),
        "tax": round(tax, 2),
        "shipping": round(shipping, 2),
        "total": round(total, 2),
    }
