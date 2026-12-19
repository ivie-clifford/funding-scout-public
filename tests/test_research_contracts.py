"""Offline contract and model-boundary tests."""
import os
import sys
import unittest
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))

from model_gateway import MockModelGateway, ModelGatewayError
from research_contracts import FounderProfile, Money, ResearchLimits


class ResearchContractTests(unittest.TestCase):
    def test_money_preserves_original_currency(self):
        amount = Money("500000", "ghs", source="user_supplied")
        self.assertEqual(amount.value, Decimal("500000"))
        self.assertEqual(amount.currency, "GHS")
        self.assertEqual(amount.source, "user_supplied")

    def test_profile_rejects_conflicting_instrument_preferences(self):
        with self.assertRaises(ValueError):
            FounderProfile(
                ("Ghana",), "fintech", "growth",
                preferred_instruments=("debt",), excluded_instruments=("debt",),
            )

    def test_limits_are_ceilings_and_must_be_positive(self):
        self.assertEqual(ResearchLimits(max_search_calls=2).max_search_calls, 2)
        with self.assertRaises(ValueError):
            ResearchLimits(max_model_calls=0)

    def test_mock_gateway_is_provider_neutral_and_bounded(self):
        gateway = MockModelGateway({"plan": [{"lanes": []}]}, max_calls=1)
        self.assertEqual(gateway.complete("plan", {})["lanes"], [])
        with self.assertRaises(ModelGatewayError):
            gateway.complete("analyze", {})
        self.assertEqual(gateway.call_counts["plan"], 1)


if __name__ == "__main__":
    unittest.main()
