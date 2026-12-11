from all_smells_demo import (
    add_to_cart,
    calculate_discount,
    calculate_tax,
    has_items,
    qualifies_for_discount,
    record_customer_contact,
    shipping_label,
    supported_region,
    supported_regions,
    within_budget,
)


def test_discount_and_fallback_behavior() -> None:
    assert calculate_discount(100, "SAVE10") == 10
    assert calculate_discount(50, "SAVE10") == 0
    assert calculate_discount(100, "SAVEbad") == 0


def test_cart_helper_and_collection_idioms() -> None:
    assert add_to_cart("book", []) == ["book"]
    assert has_items(["book"]) is True
    assert has_items([]) is False
    assert supported_region("US") is True
    assert supported_region("FR") is False
    assert supported_regions() == ["US", "CA"]


def test_budget_shipping_and_discount_eligibility() -> None:
    assert within_budget(50, 10, 100) is True
    assert within_budget(5, 10, 100) is False
    assert shipping_label("express") == "Air"
    assert shipping_label("pickup") == "Unavailable"
    assert qualifies_for_discount(100, True, "US") is True
    assert qualifies_for_discount(0, True, "US") is False


def test_tax_and_contact() -> None:
    assert calculate_tax(100) == 8.25
    assert record_customer_contact("buyer@example.test", "1234") == "buyer@example.test"
