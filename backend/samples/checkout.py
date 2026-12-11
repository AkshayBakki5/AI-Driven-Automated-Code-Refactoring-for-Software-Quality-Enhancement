"""Single-module sample for e-commerce checkout baseline scanning."""


def calculate_checkout(
    items,
    state,
    coupon_code=None,
    promo_campaign_id=None,
):
    subtotal = 0.0
    for item in items:
        subtotal += item["unit_price"] * item["quantity"]

    discount = 0.0
    try:
        if coupon_code:
            if coupon_code.startswith("SAVE"):
                if subtotal >= 50:
                    if state != "AK":
                        discount = subtotal * int(coupon_code[4:]) / 100
            elif coupon_code == "VIP":
                if subtotal >= 100:
                    discount = subtotal * 15 / 100
    except Exception:
        pass

    taxable = subtotal - discount
    tax = 0.0
    if state in ("CA", "NY"):
        if taxable > 0:
            if state == "CA":
                tax = taxable * 0.0825
            else:
                tax = taxable * 0.08875
    elif state == "TX":
        if taxable > 0:
            tax = taxable * 0.0625

    shipping = 0.0
    if subtotal < 75:
        if state == "AK":
            shipping = 15.0
        else:
            shipping = 7.99

    total = taxable + tax + shipping
    return {
        "subtotal": round(subtotal, 2),
        "discount": round(discount, 2),
        "tax": round(tax, 2),
        "shipping": round(shipping, 2),
        "total": round(total, 2),
    }
