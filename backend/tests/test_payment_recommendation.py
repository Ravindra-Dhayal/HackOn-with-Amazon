
import unittest

from datetime import date
from decimal import Decimal
from unittest.mock import patch

from backend.services.payment_recommendation import (
    rank_payment_methods,
    recommend_from_history,
    summarize_active_offers,
    get_payment_recommendation,
    load_payment_history,
    load_active_offers,
)


SERVICE = "backend.services.payment_recommendation"


class PaymentRecommendationTestCase(unittest.TestCase):

    def history_row(self, method, total, successful):
        return {
            "payment_method": method,
            "total_transactions": total,
            "successful_transactions": successful,
        }

    def offer_row(self, method, cashback, charges):
        return {
            "payment_method": method,
            "start_date": date(2026, 1, 1),
            "end_date": date(2027, 12, 31),
            "cashbacks": Decimal(str(cashback)),
            "charges": Decimal(str(charges)),
        }

    def test_empty_history(self):
        result = recommend_from_history([])

        self.assertIsNone(
            result["recommended_payment_method"]
        )

        self.assertEqual(
            result["strategy"],
            "insufficient_data",
        )

        self.assertEqual(result["alternatives"], [])

    def test_historical_recommendation(self):
        history = [
            self.history_row("UPI", 4, 4),
            self.history_row("Debit Card", 3, 3),
            self.history_row("Credit Card", 4, 3),
        ]

        result = recommend_from_history(history)

        self.assertEqual(
            result["recommended_payment_method"],
            "UPI",
        )

        self.assertEqual(
            result["strategy"],
            "historical_reliability",
        )

        self.assertEqual(
            result["historical_success_rate"],
            1.0,
        )

        self.assertEqual(
            result["smoothed_success_rate"],
            0.8333,
        )

        self.assertEqual(result["sample_size"], 4)

    def test_laplace_smoothing(self):
        history = [
            self.history_row("UPI", 1, 1),
            self.history_row("Debit Card", 10, 9),
        ]

        result = recommend_from_history(history)

        self.assertEqual(
            result["recommended_payment_method"],
            "Debit Card",
        )

        self.assertEqual(
            result["smoothed_success_rate"],
            0.8333,
        )

    def test_invalid_transaction_counts_ignored(self):
        history = [
            self.history_row("UPI", 0, 0),
            self.history_row("Debit Card", -1, 0),
            self.history_row("Credit Card", 3, 4),
            self.history_row("EMI", 3, -1),
        ]

        self.assertEqual(
            rank_payment_methods(history),
            [],
        )

    def test_unsupported_payment_method_ignored(self):
        history = [
            self.history_row("Unknown Method", 100, 100),
            self.history_row("UPI", 4, 4),
        ]

        result = recommend_from_history(history)

        self.assertEqual(
            result["recommended_payment_method"],
            "UPI",
        )

        self.assertEqual(
            len(result["alternatives"]),
            1,
        )

    def test_zero_success_transactions(self):
        history = [
            self.history_row("UPI", 4, 0),
        ]

        result = rank_payment_methods(history)

        self.assertEqual(
            result[0]["success_rate"],
            0.0,
        )

        self.assertEqual(
            result[0]["smoothed_success_rate"],
            0.1667,
        )

    def test_sample_size_tie_breaker(self):
        history = [
            self.history_row("UPI", 1, 1),
            self.history_row("Debit Card", 4, 3),
        ]

        result = rank_payment_methods(history)

        self.assertEqual(
            result[0]["payment_method"],
            "Debit Card",
        )

    def test_alphabetical_tie_breaker(self):
        history = [
            self.history_row("UPI", 4, 4),
            self.history_row("Credit Card", 4, 4),
        ]

        result = rank_payment_methods(history)

        self.assertEqual(
            result[0]["payment_method"],
            "Credit Card",
        )

    def test_data_limitation_disclosed(self):
        result = recommend_from_history([
            self.history_row("UPI", 4, 4),
        ])

        self.assertIn(
            "demo transaction data",
            result["data_limitation"],
        )

        self.assertIn(
            "do not guarantee",
            result["data_limitation"],
        )

    def test_no_active_offers(self):
        result = summarize_active_offers([])

        self.assertEqual(
            result["active_offer_count"],
            0,
        )

        self.assertEqual(
            result["offer_status"],
            "no_active_offers",
        )

        self.assertEqual(
            result["active_offers"],
            [],
        )

    def test_offer_net_benefit_calculation(self):
        result = summarize_active_offers([
            self.offer_row("Credit Card", 50, 10),
        ])

        offer = result["active_offers"][0]

        self.assertEqual(
            offer["cashback_value"],
            50.0,
        )

        self.assertEqual(
            offer["charge_value"],
            10.0,
        )

        self.assertEqual(
            offer["net_benefit_value"],
            40.0,
        )

        self.assertEqual(
            result["offer_status"],
            "available",
        )

    def test_offers_sorted_by_net_benefit(self):
        offers = [
            self.offer_row("UPI", 2, 0),
            self.offer_row("Credit Card", 50, 10),
            self.offer_row("Debit Card", 20, 5),
        ]

        result = summarize_active_offers(offers)

        self.assertEqual(
            [
                offer["payment_method"]
                for offer in result["active_offers"]
            ],
            ["Credit Card", "Debit Card", "UPI"],
        )

    def test_invalid_offers_ignored(self):
        offers = [
            self.offer_row("Unknown Method", 100, 0),
            self.offer_row("UPI", -5, 0),
            self.offer_row("Credit Card", 10, -5),
            self.offer_row("Debit Card", 20, 5),
        ]

        result = summarize_active_offers(offers)

        self.assertEqual(
            result["active_offer_count"],
            1,
        )

        self.assertEqual(
            result["active_offers"][0]["payment_method"],
            "Debit Card",
        )

    def test_negative_net_benefit_preserved(self):
        result = summarize_active_offers([
            self.offer_row("EMI", 5, 15),
        ])

        self.assertEqual(
            result["active_offers"][0]["net_benefit_value"],
            -10.0,
        )

    @patch(f"{SERVICE}.get_db_connection")
    def test_payment_history_connection_cleanup(
        self,
        mock_connection_factory,
    ):
        connection = mock_connection_factory.return_value
        cursor = connection.cursor.return_value

        cursor.fetchall.return_value = [
            self.history_row("UPI", 4, 4),
        ]

        result = load_payment_history()

        self.assertEqual(len(result), 1)

        connection.cursor.assert_called_once_with(
            dictionary=True
        )

        cursor.close.assert_called_once()
        connection.close.assert_called_once()

    @patch(f"{SERVICE}.get_db_connection")
    def test_active_offer_date_parameters(
        self,
        mock_connection_factory,
    ):
        connection = mock_connection_factory.return_value
        cursor = connection.cursor.return_value

        cursor.fetchall.return_value = []

        as_of = date(2026, 12, 26)

        result = load_active_offers(as_of)

        self.assertEqual(result, [])

        sql, params = cursor.execute.call_args.args

        self.assertIn("start_date <= %s", sql)
        self.assertIn("end_date >= %s", sql)

        self.assertEqual(
            params,
            (as_of, as_of),
        )

        cursor.close.assert_called_once()
        connection.close.assert_called_once()

    @patch(f"{SERVICE}.get_db_connection")
    def test_connection_closed_after_query_failure(
        self,
        mock_connection_factory,
    ):
        connection = mock_connection_factory.return_value
        cursor = connection.cursor.return_value

        cursor.execute.side_effect = RuntimeError(
            "Simulated query failure"
        )

        with self.assertRaises(RuntimeError):
            load_payment_history()

        cursor.close.assert_called_once()
        connection.close.assert_called_once()

    @patch(f"{SERVICE}.load_active_offers")
    @patch(f"{SERVICE}.load_payment_history")
    def test_combined_recommendation(
        self,
        mock_history,
        mock_offers,
    ):
        mock_history.return_value = [
            self.history_row("UPI", 4, 4),
            self.history_row("Credit Card", 4, 3),
        ]

        mock_offers.return_value = [
            self.offer_row("Credit Card", 50, 10),
        ]

        result = get_payment_recommendation()

        self.assertEqual(
            result["recommended_payment_method"],
            "UPI",
        )

        self.assertEqual(
            result["active_offer_count"],
            1,
        )

        self.assertEqual(
            result["active_offers"][0]["payment_method"],
            "Credit Card",
        )

        self.assertEqual(
            result["as_of"],
            date.today().isoformat(),
        )

        mock_history.assert_called_once_with()
        mock_offers.assert_called_once_with(date.today())


if __name__ == "__main__":
    unittest.main()
