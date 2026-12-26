
import unittest

from uuid import uuid4
from unittest.mock import patch

from backend.server import app
from backend.services.checkout_service import (
    CheckoutConflictError,
    CheckoutBusyError,
)


CHECKOUT_FUNCTION = "backend.server.execute_checkout"
NOTIFICATION_FUNCTION = "backend.server.check_budget_limit"


class CheckoutAPITestCase(unittest.TestCase):

    def setUp(self):
        self.client = app.test_client()

        self.checkout_id = str(uuid4())

        self.payload = {
            "checkoutId": self.checkout_id,
            "cartItems": {
                "1": 2,
                "2": 1,
            },
            "paymentMethod": "UPI",
        }

        self.receipt = {
            "message": "checkout successful",
            "checkout_id": self.checkout_id,
            "total_amount": 417.0,
            "total_items": 3,
            "payment_method": "UPI",
            "order_ids": [1, 2],
            "total_savings": 0.0,
        }

        self.checkout_mock = patch(
            CHECKOUT_FUNCTION
        ).start()

        self.notification_mock = patch(
            NOTIFICATION_FUNCTION
        ).start()

        self.addCleanup(patch.stopall)

    def post(self, payload=None):
        if payload is None:
            payload = self.payload

        return self.client.post(
            "/checkout",
            json=payload,
        )

    def assert_no_checkout(self):
        self.checkout_mock.assert_not_called()
        self.notification_mock.assert_not_called()

    def test_successful_checkout(self):
        self.checkout_mock.return_value = (
            self.receipt,
            False,
        )

        response = self.post()

        self.assertEqual(response.status_code, 200)

        data = response.get_json()

        self.assertEqual(
            data,
            {
                **self.receipt,
                "replayed": False,
            },
        )

        self.checkout_mock.assert_called_once()

        arguments = self.checkout_mock.call_args.kwargs

        self.assertEqual(
            arguments["checkout_id"],
            self.checkout_id,
        )

        self.assertEqual(arguments["user_id"], 1)

        self.assertEqual(
            arguments["payment_method"],
            "UPI",
        )

        self.assertEqual(
            arguments["validated_cart"]["total_amount"],
            417,
        )

        self.assertEqual(
            arguments["validated_cart"]["total_quantity"],
            3,
        )

        self.notification_mock.assert_called_once_with(1)

    def test_replayed_checkout(self):
        self.checkout_mock.return_value = (
            self.receipt,
            True,
        )

        response = self.post()

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.get_json(),
            {
                **self.receipt,
                "replayed": True,
            },
        )

        self.checkout_mock.assert_called_once()
        self.notification_mock.assert_not_called()

    def test_invalid_request_body(self):
        for payload in [
            [],
            "invalid",
            123,
            True,
        ]:
            with self.subTest(payload=payload):

                response = self.post(payload)

                self.assertEqual(
                    response.status_code,
                    400,
                )

        self.assert_no_checkout()

    def test_malformed_json(self):
        response = self.client.post(
            "/checkout",
            data="{invalid json",
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assert_no_checkout()

    def test_missing_checkout_id(self):
        payload = self.payload.copy()
        del payload["checkoutId"]

        response = self.post(payload)

        self.assertEqual(response.status_code, 400)
        self.assert_no_checkout()

    def test_invalid_checkout_id(self):
        for checkout_id in [
            "",
            "invalid",
            123,
            None,
            "00000000-0000-0000-0000-000000000000",
        ]:
            with self.subTest(checkout_id=checkout_id):

                response = self.post({
                    **self.payload,
                    "checkoutId": checkout_id,
                })

                self.assertEqual(
                    response.status_code,
                    400,
                )

        self.assert_no_checkout()

    def test_invalid_payment_method(self):
        for method in [
            "",
            "Unknown Method",
            None,
            123,
            [],
        ]:
            with self.subTest(method=method):

                response = self.post({
                    **self.payload,
                    "paymentMethod": method,
                })

                self.assertEqual(
                    response.status_code,
                    400,
                )

        self.assert_no_checkout()

    def test_invalid_cart(self):
        for cart in [
            None,
            {},
            [],
            {"999": 1},
            {"1": -1},
            {"1": 101},
            {"1": True},
            {"1": "2"},
        ]:
            with self.subTest(cart=cart):

                response = self.post({
                    **self.payload,
                    "cartItems": cart,
                })

                self.assertEqual(
                    response.status_code,
                    400,
                )

        self.assert_no_checkout()

    def test_checkout_conflict(self):
        self.checkout_mock.side_effect = (
            CheckoutConflictError(
                "Checkout request conflict"
            )
        )

        response = self.post()

        self.assertEqual(response.status_code, 409)

        self.assertEqual(
            response.get_json()["code"],
            "CHECKOUT_CONFLICT",
        )

        self.notification_mock.assert_not_called()

    def test_checkout_busy(self):
        self.checkout_mock.side_effect = (
            CheckoutBusyError(
                "Checkout temporarily busy"
            )
        )

        response = self.post()

        self.assertEqual(response.status_code, 503)

        self.assertEqual(
            response.get_json()["code"],
            "CHECKOUT_BUSY",
        )

        self.notification_mock.assert_not_called()

    def test_unconfirmed_checkout(self):
        self.checkout_mock.side_effect = RuntimeError(
            "Simulated internal database failure"
        )

        with self.assertLogs(app.logger, level="ERROR"):
            response = self.post()

        self.assertEqual(response.status_code, 500)

        data = response.get_json()

        self.assertEqual(
            data["code"],
            "CHECKOUT_UNCONFIRMED",
        )

        self.assertNotIn(
            "Simulated internal database failure",
            str(data),
        )

        self.notification_mock.assert_not_called()

    def test_notification_failure_does_not_fail_checkout(self):
        self.checkout_mock.return_value = (
            self.receipt,
            False,
        )

        self.notification_mock.side_effect = RuntimeError(
            "Simulated email failure"
        )

        with self.assertLogs(app.logger, level="ERROR"):
            response = self.post()

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.get_json()["checkout_id"],
            self.checkout_id,
        )

        self.assertFalse(
            response.get_json()["replayed"]
        )

    def test_client_supplied_price_not_trusted(self):
        self.checkout_mock.return_value = (
            self.receipt,
            False,
        )

        response = self.post({
            **self.payload,
            "totalAmount": 1,
            "totalItems": 999,
            "totalSavings": 9999,
            "userId": 999,
        })

        self.assertEqual(response.status_code, 200)

        arguments = self.checkout_mock.call_args.kwargs

        self.assertEqual(arguments["user_id"], 1)

        self.assertEqual(
            arguments["validated_cart"]["total_amount"],
            417,
        )

        self.assertEqual(
            arguments["validated_cart"]["total_quantity"],
            3,
        )

    def test_get_method_not_allowed(self):
        response = self.client.get("/checkout")

        self.assertEqual(response.status_code, 405)
        self.assert_no_checkout()


if __name__ == "__main__":
    unittest.main()
