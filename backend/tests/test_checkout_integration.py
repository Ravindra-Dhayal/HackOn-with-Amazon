
import os
import json
import unittest

from uuid import uuid4
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from backend.config import get_db_config
from backend.server import PRODUCTS
from backend.services.cart_service import validate_cart
from backend.services.checkout_service import (
    execute_checkout,
    CheckoutConflictError,
)

import mysql.connector


TEST_DATABASE = "hackonamazon_test"

RUN_INTEGRATION_TESTS = (
    os.environ.get("RUN_CHECKOUT_INTEGRATION_TESTS") == "1"
)

CONNECTION_PATCH = (
    "backend.services.checkout_service.get_db_connection"
)


def get_test_connection():
    config = get_db_config()
    config["database"] = TEST_DATABASE

    connection = mysql.connector.connect(**config)
    cursor = connection.cursor()

    try:
        cursor.execute("SELECT DATABASE()")

        if cursor.fetchone()[0] != TEST_DATABASE:
            raise RuntimeError("Unsafe database connection")

        if connection.autocommit:
            raise RuntimeError("Autocommit must be disabled")

    except Exception:
        cursor.close()
        connection.close()
        raise

    cursor.close()

    return connection


class ControlledCommitFailure(Exception):
    pass


class FailingCommitConnection:

    def __init__(self, connection):
        self.connection = connection
        self.rollback_called = False
        self.commit_attempted = False

    def __getattr__(self, name):
        return getattr(self.connection, name)

    def commit(self):
        self.commit_attempted = True

        raise ControlledCommitFailure(
            "Simulated failure before commit"
        )

    def rollback(self):
        self.rollback_called = True
        return self.connection.rollback()


class LostCommitResponseConnection:

    def __init__(self, connection):
        self.connection = connection

    def __getattr__(self, name):
        return getattr(self.connection, name)

    def commit(self):
        self.connection.commit()

        raise ControlledCommitFailure(
            "Simulated failure after successful commit"
        )


@unittest.skipUnless(
    RUN_INTEGRATION_TESTS,
    "MySQL integration tests require explicit opt-in",
)
class CheckoutIntegrationTestCase(unittest.TestCase):

    def setUp(self):
        self.checkout_ids = set()

        self.user_id = (
            1000000000 + uuid4().int % 1000000000
        )

        self.budget_created = False

        self.addCleanup(self.cleanup_test_records)

        self.connection_patch = patch(
            CONNECTION_PATCH,
            side_effect=get_test_connection,
        )

        self.connection_patch.start()
        self.addCleanup(self.connection_patch.stop)

    def query(self, sql, params=()):
        connection = get_test_connection()
        cursor = connection.cursor()

        try:
            cursor.execute(sql, params)
            return cursor.fetchall()

        finally:
            cursor.close()
            connection.close()

    def create_budget(self, expired=False):
        connection = get_test_connection()
        cursor = connection.cursor()

        try:
            if expired:
                validity = "DATE_SUB(NOW(), INTERVAL 1 DAY)"
            else:
                validity = "DATE_ADD(NOW(), INTERVAL 30 DAY)"

            cursor.execute(
                f"""
                INSERT INTO budget (
                    user_id,
                    amount,
                    spend_amount,
                    valid_till
                )
                VALUES (%s, 5000, 1000, {validity})
                """,
                (self.user_id,),
            )

            connection.commit()
            self.budget_created = True

        except Exception:
            connection.rollback()
            raise

        finally:
            cursor.close()
            connection.close()

    def new_checkout_id(self):
        checkout_id = str(uuid4())
        self.checkout_ids.add(checkout_id)
        return checkout_id

    def checkout(
        self,
        checkout_id,
        items=None,
        method="UPI",
        user_id=None,
    ):
        if items is None:
            items = {"1": 2, "2": 1}

        cart = validate_cart(items, PRODUCTS)

        return execute_checkout(
            checkout_id=checkout_id,
            user_id=(
                self.user_id
                if user_id is None
                else user_id
            ),
            payment_method=method,
            validated_cart=cart,
        )

    def checkout_records(self, checkout_id):
        return self.query(
            """
            SELECT
                checkout_id,
                user_id,
                payment_method,
                total_amount,
                total_items,
                response_json
            FROM checkout_requests
            WHERE checkout_id = %s
            """,
            (checkout_id,),
        )

    def order_records(self, checkout_id):
        return self.query(
            """
            SELECT
                `Order ID`,
                `Product Name`,
                `Quantity`,
                `Amount (USD)`,
                `Savings (USD)`
            FROM orders
            WHERE checkout_id = %s
            ORDER BY `Order ID`
            """,
            (checkout_id,),
        )

    def spending(self):
        rows = self.query(
            """
            SELECT spend_amount
            FROM budget
            WHERE user_id = %s
            """,
            (self.user_id,),
        )

        return rows[0][0] if rows else None

    def cleanup_test_records(self):
        connection = get_test_connection()
        cursor = connection.cursor()

        try:
            for checkout_id in self.checkout_ids:
                cursor.execute(
                    """
                    DELETE FROM orders
                    WHERE checkout_id = %s
                    """,
                    (checkout_id,),
                )

                cursor.execute(
                    """
                    DELETE FROM checkout_requests
                    WHERE checkout_id = %s
                    """,
                    (checkout_id,),
                )

            if self.budget_created:
                cursor.execute(
                    """
                    DELETE FROM budget
                    WHERE user_id = %s
                    """,
                    (self.user_id,),
                )

            connection.commit()

        except Exception:
            connection.rollback()
            raise

        finally:
            cursor.close()
            connection.close()

    def test_successful_checkout(self):
        self.create_budget()

        checkout_id = self.new_checkout_id()

        response, replayed = self.checkout(checkout_id)

        self.assertFalse(replayed)
        self.assertEqual(response["checkout_id"], checkout_id)
        self.assertEqual(response["total_amount"], 417)
        self.assertEqual(response["total_items"], 3)
        self.assertEqual(response["payment_method"], "UPI")
        self.assertEqual(response["total_savings"], 0)

        records = self.checkout_records(checkout_id)
        orders = self.order_records(checkout_id)

        self.assertEqual(len(records), 1)
        self.assertEqual(len(orders), 2)

        self.assertEqual(
            json.loads(records[0][5]),
            response,
        )

        self.assertEqual(
            [row[0] for row in orders],
            response["order_ids"],
        )

        self.assertEqual(
            sum(row[2] for row in orders),
            3,
        )

        self.assertEqual(
            sum(row[3] for row in orders),
            417,
        )

        self.assertEqual(self.spending(), 1417)

    def test_duplicate_checkout(self):
        self.create_budget()

        checkout_id = self.new_checkout_id()

        original, first_replayed = self.checkout(
            checkout_id
        )

        before = self.order_records(checkout_id)

        repeated, second_replayed = self.checkout(
            checkout_id
        )

        self.assertFalse(first_replayed)
        self.assertTrue(second_replayed)
        self.assertEqual(original, repeated)

        self.assertEqual(
            self.order_records(checkout_id),
            before,
        )

        self.assertEqual(
            len(self.checkout_records(checkout_id)),
            1,
        )

        self.assertEqual(self.spending(), 1417)

    def test_checkout_conflicts(self):
        self.create_budget()

        checkout_id = self.new_checkout_id()

        self.checkout(checkout_id)

        original_orders = self.order_records(checkout_id)
        original_checkout = self.checkout_records(checkout_id)

        cases = [
            {
                "items": {"1": 3, "2": 1},
            },
            {
                "method": "Credit Card",
            },
            {
                "user_id": self.user_id + 1,
            },
        ]

        for case in cases:
            with self.subTest(case=case):

                with self.assertRaises(
                    CheckoutConflictError
                ):
                    self.checkout(
                        checkout_id,
                        **case,
                    )

                self.assertEqual(
                    self.order_records(checkout_id),
                    original_orders,
                )

                self.assertEqual(
                    self.checkout_records(checkout_id),
                    original_checkout,
                )

                self.assertEqual(
                    self.spending(),
                    1417,
                )

    def test_concurrent_identical_requests(self):
        self.create_budget()

        checkout_id = self.new_checkout_id()

        workers = 5
        barrier = Barrier(workers)

        def submit(_):
            barrier.wait(timeout=15)

            return self.checkout(
                checkout_id,
                items={"1": 1},
            )

        with ThreadPoolExecutor(
            max_workers=workers
        ) as executor:

            results = list(
                executor.map(submit, range(workers))
            )

        self.assertEqual(
            sum(not replayed for _, replayed in results),
            1,
        )

        self.assertEqual(
            sum(replayed for _, replayed in results),
            4,
        )

        self.assertTrue(
            all(
                response == results[0][0]
                for response, _ in results
            )
        )

        self.assertEqual(
            len(self.checkout_records(checkout_id)),
            1,
        )

        self.assertEqual(
            len(self.order_records(checkout_id)),
            1,
        )

        self.assertEqual(self.spending(), 1059)

    def test_concurrent_distinct_requests(self):
        self.create_budget()

        workers = 5
        barrier = Barrier(workers)

        checkout_ids = [
            self.new_checkout_id()
            for _ in range(workers)
        ]

        def submit(checkout_id):
            barrier.wait(timeout=15)

            return self.checkout(
                checkout_id,
                items={"1": 1},
            )

        with ThreadPoolExecutor(
            max_workers=workers
        ) as executor:

            results = list(
                executor.map(submit, checkout_ids)
            )

        order_ids = []

        for response, replayed in results:
            self.assertFalse(replayed)
            self.assertEqual(response["total_amount"], 59)
            order_ids.extend(response["order_ids"])

        self.assertEqual(len(order_ids), workers)

        self.assertEqual(
            len(set(order_ids)),
            workers,
        )

        for checkout_id in checkout_ids:

            self.assertEqual(
                len(self.checkout_records(checkout_id)),
                1,
            )

            self.assertEqual(
                len(self.order_records(checkout_id)),
                1,
            )

        self.assertEqual(self.spending(), 1295)

    def test_rollback_and_retry(self):
        self.create_budget()

        checkout_id = self.new_checkout_id()

        connection = FailingCommitConnection(
            get_test_connection()
        )

        with patch(
            CONNECTION_PATCH,
            return_value=connection,
        ):
            with self.assertRaises(
                ControlledCommitFailure
            ):
                self.checkout(checkout_id)

        self.assertTrue(connection.commit_attempted)
        self.assertTrue(connection.rollback_called)

        self.assertEqual(
            self.checkout_records(checkout_id),
            [],
        )

        self.assertEqual(
            self.order_records(checkout_id),
            [],
        )

        self.assertEqual(self.spending(), 1000)

        response, replayed = self.checkout(checkout_id)

        self.assertFalse(replayed)
        self.assertEqual(response["total_amount"], 417)

        self.assertEqual(
            len(self.order_records(checkout_id)),
            2,
        )

        self.assertEqual(self.spending(), 1417)

    def test_expired_budget(self):
        self.create_budget(expired=True)

        checkout_id = self.new_checkout_id()

        response, replayed = self.checkout(
            checkout_id
        )

        self.assertFalse(replayed)
        self.assertEqual(response["total_amount"], 417)
        self.assertEqual(self.spending(), 1000)

        self.assertEqual(
            len(self.order_records(checkout_id)),
            2,
        )

    def test_missing_budget(self):
        checkout_id = self.new_checkout_id()

        self.assertIsNone(self.spending())

        response, replayed = self.checkout(
            checkout_id
        )

        self.assertFalse(replayed)
        self.assertEqual(response["total_amount"], 417)
        self.assertIsNone(self.spending())

        self.assertEqual(
            len(self.order_records(checkout_id)),
            2,
        )

    def test_post_commit_response_failure(self):
        self.create_budget()

        checkout_id = self.new_checkout_id()

        connection = LostCommitResponseConnection(
            get_test_connection()
        )

        with patch(
            CONNECTION_PATCH,
            return_value=connection,
        ):
            with self.assertRaises(
                ControlledCommitFailure
            ):
                self.checkout(checkout_id)

        records = self.checkout_records(checkout_id)

        self.assertEqual(len(records), 1)

        self.assertEqual(
            len(self.order_records(checkout_id)),
            2,
        )

        self.assertEqual(self.spending(), 1417)

        original_receipt = json.loads(records[0][5])

        response, replayed = self.checkout(checkout_id)

        self.assertTrue(replayed)
        self.assertEqual(response, original_receipt)

        self.assertEqual(
            len(self.order_records(checkout_id)),
            2,
        )

        self.assertEqual(self.spending(), 1417)


if __name__ == "__main__":
    unittest.main()
