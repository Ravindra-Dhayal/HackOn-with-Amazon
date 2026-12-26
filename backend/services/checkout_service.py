import hashlib
import json
import logging

from backend.config import get_db_connection
from uuid import UUID


class CheckoutConflictError(Exception):
    """Checkout ID was reused with a different request."""


class CheckoutBusyError(Exception):
    """Checkout could not acquire the database lock."""


def validate_checkout_id(checkout_id):
    if not isinstance(checkout_id, str):
        raise ValueError("A valid checkout ID is required")

    try:
        parsed_id = UUID(checkout_id)
    except ValueError:
        raise ValueError("Invalid checkout ID") from None

    if parsed_id.version != 4:
        raise ValueError("Checkout ID must be a UUID version 4")

    return str(parsed_id)


def generate_request_hash(
    user_id,
    payment_method,
    validated_cart,
):
    normalized_items = [
        {
            "product_id": str(item["product"]["id"]),
            "quantity": item["quantity"],
        }
        for item in validated_cart["items"]
    ]

    normalized_items.sort(
        key=lambda item: item["product_id"]
    )

    payload = {
        "user_id": user_id,
        "payment_method": payment_method,
        "items": normalized_items,
    }

    canonical_payload = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )

    return hashlib.sha256(
        canonical_payload.encode("utf-8")
    ).hexdigest()


logger = logging.getLogger(__name__)

ORDER_LOCK_NAME = "hackonamazon_order_id_lock"


def execute_checkout(
    checkout_id,
    user_id,
    payment_method,
    validated_cart,
):
    checkout_id = validate_checkout_id(checkout_id)

    request_hash = generate_request_hash(
        user_id,
        payment_method,
        validated_cart,
    )

    total_amount = validated_cart["total_amount"]
    total_quantity = validated_cart["total_quantity"]

    connection = None
    cursor = None
    lock_acquired = False

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        # Serialize checkout operations across backend workers.
        cursor.execute(
            "SELECT GET_LOCK(%s, %s)",
            (ORDER_LOCK_NAME, 10),
        )

        lock_result = cursor.fetchone()

        if not lock_result or lock_result[0] != 1:
            raise CheckoutBusyError(
                "Checkout is busy. Please try again."
            )

        lock_acquired = True

        # Check whether this checkout was already completed.
        cursor.execute(
            """
            SELECT request_hash, response_json
            FROM checkout_requests
            WHERE checkout_id = %s
            FOR UPDATE
            """,
            (checkout_id,),
        )

        existing_checkout = cursor.fetchone()

        if existing_checkout is not None:
            existing_hash, saved_response = existing_checkout

            if existing_hash != request_hash:
                raise CheckoutConflictError(
                    "Checkout ID has already been used "
                    "with a different request."
                )

            if isinstance(saved_response, (str, bytes)):
                saved_response = json.loads(saved_response)

            connection.rollback()

            return saved_response, True

        # Generate order IDs while holding the shared lock.
        cursor.execute(
            "SELECT MAX(`Order ID`) FROM orders"
        )

        last_order_id = cursor.fetchone()[0] or 0

        order_ids = list(
            range(
                last_order_id + 1,
                last_order_id
                + len(validated_cart["items"])
                + 1,
            )
        )

        response = {
            "message": "checkout successful",
            "checkout_id": checkout_id,
            "total_amount": float(total_amount),
            "total_items": total_quantity,
            "payment_method": payment_method,
            "order_ids": order_ids,
            "total_savings": 0.0,
        }

        # Insert parent record before inserting child orders.
        cursor.execute(
            """
            INSERT INTO checkout_requests (
                checkout_id,
                request_hash,
                user_id,
                payment_method,
                total_amount,
                total_items,
                response_json
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                checkout_id,
                request_hash,
                user_id,
                payment_method,
                total_amount,
                total_quantity,
                json.dumps(response),
            ),
        )

        for order_id, item in zip(
            order_ids,
            validated_cart["items"],
        ):
            product = item["product"]

            cursor.execute(
                """
                INSERT INTO orders (
                    `Order ID`,
                    `Product Name`,
                    `Category`,
                    `Purchase Date`,
                    `Amount (USD)`,
                    `Quantity`,
                    `Payment Method`,
                    `Savings (USD)`,
                    `Bank Name`,
                    `Card Type`,
                    checkout_id
                )
                VALUES (
                    %s, %s, %s, NOW(), %s,
                    %s, %s, %s, %s, %s, %s
                )
                """,
                (
                    order_id,
                    product["name"],
                    product["category"],
                    item["amount"],
                    item["quantity"],
                    payment_method,
                    0,
                    None,
                    None,
                    checkout_id,
                ),
            )

        # Update only an active budget.
        cursor.execute(
            """
            UPDATE budget
            SET spend_amount =
                COALESCE(spend_amount, 0) + %s
            WHERE user_id = %s
              AND valid_till >= NOW()
            """,
            (
                total_amount,
                user_id,
            ),
        )

        # Checkout, orders and budget are committed together.
        connection.commit()

        return response, False

    except Exception:
        if connection is not None:
            try:
                connection.rollback()
            except Exception:
                logger.exception(
                    "Checkout rollback failed"
                )

        raise

    finally:
        if lock_acquired and cursor is not None:
            try:
                cursor.execute(
                    "SELECT RELEASE_LOCK(%s)",
                    (ORDER_LOCK_NAME,),
                )

                cursor.fetchone()

            except Exception:
                logger.exception(
                    "Unable to release checkout lock"
                )

        if cursor is not None:
            try:
                cursor.close()
            except Exception:
                logger.exception(
                    "Unable to close checkout cursor"
                )

        if connection is not None:
            try:
                connection.close()
            except Exception:
                logger.exception(
                    "Unable to close checkout connection"
                )
