
MAX_PRODUCT_QUANTITY = 100


def validate_cart(items, products):
    if not isinstance(items, dict):
        raise ValueError("Invalid cart data")

    valid_product_ids = {
        str(product["id"])
        for product in products
    }

    if not set(items.keys()).issubset(valid_product_ids):
        raise ValueError("Cart contains unknown products")

    validated_items = []
    total_amount = 0
    total_quantity = 0

    for product in products:
        product_id = str(product["id"])
        quantity = items.get(product_id, 0)

        if isinstance(quantity, bool) or not isinstance(
            quantity, int
        ):
            raise ValueError("Invalid product quantity")

        if quantity < 0:
            raise ValueError(
                "Product quantity cannot be negative"
            )

        if quantity > MAX_PRODUCT_QUANTITY:
            raise ValueError(
                f"Maximum quantity per product is "
                f"{MAX_PRODUCT_QUANTITY}"
            )

        if quantity == 0:
            continue

        line_total = product["price"] * quantity

        total_amount += line_total
        total_quantity += quantity

        validated_items.append({
            "product": product,
            "quantity": quantity,
            "amount": line_total,
        })

    if not validated_items:
        raise ValueError("Cart is empty")

    return {
        "items": validated_items,
        "total_amount": total_amount,
        "total_quantity": total_quantity,
    }
