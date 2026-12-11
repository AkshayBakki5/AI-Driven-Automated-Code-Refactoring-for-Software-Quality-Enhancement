import pytest

from checkout import calculate_checkout


def test_checkout_calculates_tax_and_shipping() -> None:
    result = calculate_checkout(
        [{"unit_price": 10.0, "quantity": 2}],
        state="CA",
    )

    assert result == {
        "subtotal": 20.0,
        "discount": 0.0,
        "tax": 1.65,
        "shipping": 7.99,
        "total": 29.64,
    }


def test_checkout_applies_valid_percent_coupon() -> None:
    result = calculate_checkout(
        [{"unit_price": 50.0, "quantity": 2}],
        state="CA",
        coupon_code="SAVE10",
    )

    assert result["discount"] == 10.0
    assert result["tax"] == pytest.approx(7.43)
    assert result["shipping"] == 0.0
    assert result["total"] == pytest.approx(97.42)


def test_malformed_coupon_preserves_current_silent_fallback() -> None:
    result = calculate_checkout(
        [{"unit_price": 50.0, "quantity": 2}],
        state="CA",
        coupon_code="SAVEbad",
    )

    assert result["discount"] == 0.0
    assert result["total"] == pytest.approx(108.25)
