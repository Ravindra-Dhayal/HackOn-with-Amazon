
import unittest

from backend.services.cart_service import (
    validate_cart,
    MAX_PRODUCT_QUANTITY,
)


class CartServiceTestCase(unittest.TestCase):

    def setUp(self):
        self.products = [
            {
                "id": 1,
                "name": "Travel BagPack",
                "price": 59,
                "category": "Luggage",
            },
            {
                "id": 2,
                "name": "Apple AirPods",
                "price": 299,
                "category": "Electronics",
            },
        ]

    def validate(self, items):
        return validate_cart(items, self.products)

    def test_single_product(self):
        result = self.validate({"1": 2})

        self.assertEqual(result["total_amount"], 118)
        self.assertEqual(result["total_quantity"], 2)
        self.assertEqual(len(result["items"]), 1)

    def test_multiple_products(self):
        result = self.validate({
            "1": 2,
            "2": 1,
        })

        self.assertEqual(result["total_amount"], 417)
        self.assertEqual(result["total_quantity"], 3)
        self.assertEqual(len(result["items"]), 2)

    def test_zero_quantity_ignored(self):
        result = self.validate({
            "1": 0,
            "2": 1,
        })

        self.assertEqual(result["total_amount"], 299)
        self.assertEqual(result["total_quantity"], 1)
        self.assertEqual(len(result["items"]), 1)

    def test_empty_cart_rejected(self):
        for items in [
            {},
            {"1": 0},
            {"1": 0, "2": 0},
        ]:
            with self.subTest(items=items):
                with self.assertRaises(ValueError):
                    self.validate(items)

    def test_invalid_cart_type(self):
        for items in [
            None,
            [],
            "invalid",
            123,
            True,
        ]:
            with self.subTest(items=items):
                with self.assertRaises(ValueError):
                    self.validate(items)

    def test_unknown_product_rejected(self):
        for items in [
            {"999": 1},
            {"1": 1, "999": 1},
            {"999": 0},
        ]:
            with self.subTest(items=items):
                with self.assertRaises(ValueError):
                    self.validate(items)

    def test_negative_quantity_rejected(self):
        with self.assertRaises(ValueError):
            self.validate({"1": -1})

    def test_invalid_quantity_type(self):
        for quantity in [
            True,
            False,
            1.5,
            "2",
            None,
            [],
            {},
        ]:
            with self.subTest(quantity=quantity):
                with self.assertRaises(ValueError):
                    self.validate({"1": quantity})

    def test_maximum_quantity_allowed(self):
        result = self.validate({
            "1": MAX_PRODUCT_QUANTITY,
        })

        self.assertEqual(
            result["total_quantity"],
            MAX_PRODUCT_QUANTITY,
        )

        self.assertEqual(
            result["total_amount"],
            59 * MAX_PRODUCT_QUANTITY,
        )

    def test_quantity_above_maximum_rejected(self):
        with self.assertRaises(ValueError):
            self.validate({
                "1": MAX_PRODUCT_QUANTITY + 1,
            })

    def test_server_catalog_price_used(self):
        result = self.validate({"2": 2})

        item = result["items"][0]

        self.assertEqual(item["product"]["price"], 299)
        self.assertEqual(item["amount"], 598)
        self.assertEqual(result["total_amount"], 598)

    def test_input_cart_not_modified(self):
        items = {
            "1": 2,
            "2": 1,
        }

        original = items.copy()

        self.validate(items)

        self.assertEqual(items, original)

    def test_cart_order_does_not_change_totals(self):
        first = self.validate({
            "1": 2,
            "2": 1,
        })

        second = self.validate({
            "2": 1,
            "1": 2,
        })

        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
