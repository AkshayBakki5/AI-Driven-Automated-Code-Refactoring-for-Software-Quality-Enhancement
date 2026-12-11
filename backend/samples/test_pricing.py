import pytest

from pricing import quote_price, shipping_fee


def test_shipping_fee_uses_zone_dispatch() -> None:
    assert shipping_fee("local") == 4.99
    assert shipping_fee("regional") == 8.99
    assert shipping_fee("remote") == 17.50


def test_quote_applies_coupon_tax_and_shipping() -> None:
    result = quote_price(
        50.0,
        coupon_code="SAVE10",
        zone="local",
        email="customer@example.test",
        card_number="4111111111111111",
    )

    assert result["discount"] == 5.0
    assert result["tax"] == pytest.approx(3.71)
    assert result["shipping"] == 6.24
    assert result["total"] == pytest.approx(54.95)


def test_malformed_coupon_keeps_the_undiscounted_fallback() -> None:
    result = quote_price(50.0, coupon_code="SAVEbad")

    assert result["discount"] == 0.0
    assert result["total"] == pytest.approx(59.12)
