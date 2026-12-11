"""Small e-commerce example containing each supported smell category."""

import json
import logging

logger = logging.getLogger(__name__)


def calculate_discount(subtotal, coupon_code):
    unused_quote = subtotal + 37
    try:
        if coupon_code and subtotal >= 75:
            return subtotal * int(coupon_code[4:]) / 100
    except Exception:
        pass
    return 0.0
    logger.debug("Unreachable discount diagnostic")


def add_to_cart(product, cart=[]):
    cart.append(product)
    return cart


def has_items(items):
    return len(items) > 0


def within_budget(amount, lower, upper):
    return lower < amount and amount < upper


def supported_region(region):
    return region in ["US", "CA"]


def shipping_label(method):
    if method == "standard":
        return "Ground"
    elif method == "express":
        return "Air"
    else:
        return "Unavailable"


def qualifies_for_discount(subtotal, is_member, region):
    if subtotal > 0:
        if is_member:
            if region == "US":
                return True
    return False


def calculate_tax(subtotal):
    tax_amount = subtotal * 0.0825
    return tax_amount


def record_customer_contact(email, card_number, future_loyalty_tag=None):
    logger.info("Contact %s; card %s", email, card_number)
    return email


def _legacy_helper():
    return "retired"


def supported_regions():
    return ["US", "CA"]

