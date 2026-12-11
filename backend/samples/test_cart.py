from cart import add_to_cart, cart_subtotal


def test_add_to_cart_creates_an_independent_line() -> None:
    cart = add_to_cart([], sku="book", quantity=2)

    assert cart == [
        {
            "sku": "book",
            "quantity": 2,
            "line_total": 39.98,
            "priority": False,
        }
    ]


def test_priority_item_marks_the_previous_line() -> None:
    cart = [{"sku": "book", "quantity": 1, "line_total": 19.99, "priority": False}]

    result = add_to_cart(cart, sku="priority", quantity=1)

    assert result[0]["priority"] is True
    assert result[1]["sku"] == "priority"
    assert cart_subtotal(result) == 39.98
