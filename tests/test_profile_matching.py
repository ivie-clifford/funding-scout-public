"""Offline profile matching tests: supplied official evidence is not live verification."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))

from funding_core import FounderProfile, search_query
from profile_matching import BusinessProfile, ReviewedCriterion, evaluate, strategic_fit
from datetime import date


class ProfileMatchingTests(unittest.TestCase):
    def setUp(self):
        self.profile = BusinessProfile(
            discovery=FounderProfile(
                "Nigeria", "electric mobility", "revenue-generating", "matching capital",
                "avoid training-only accelerators"
            ),
            registered_country="Nigeria",
            operating_countries=("Nigeria",),
            annual_revenue_usd="150000",
            matching_capital_usd="30000",
            exclude_noncash_programs=True,
        )

    def test_can_update_company_without_mutating_original(self):
        updated = self.profile.updated(annual_revenue_usd="225000")
        self.assertEqual(self.profile.annual_revenue_usd, "150000")
        self.assertEqual(updated.annual_revenue_usd, "225000")

    def test_matching_compares_evidence_criterion_by_criterion(self):
        rules = [
            ReviewedCriterion("registered_country", "Nigeria", "https://funder.example.org/call", True),
            ReviewedCriterion("minimum_annual_revenue_usd", "100000", "https://funder.example.org/call", True),
            ReviewedCriterion("minimum_matching_capital_usd", "50000", "https://funder.example.org/call", True),
        ]
        result = evaluate(self.profile, rules)
        self.assertEqual([x["status"] for x in result["criteria"]], ["met", "met", "not_met"])
        self.assertEqual(result["summary"], "reviewed_requirement_conflict")

    def test_missing_profile_information_remains_unknown(self):
        result = evaluate(
            self.profile.updated(annual_revenue_usd=""),
            [ReviewedCriterion("minimum_annual_revenue_usd", "100000", "https://funder.example.org", True)]
        )
        self.assertEqual(result["criteria"][0]["status"], "unknown")
        self.assertEqual(result["summary"], "potential_fit_needs_confirmation")

    def test_secondary_article_cannot_create_verified_requirements(self):
        rule = ReviewedCriterion(
            "registered_country", "Nigeria", "https://news.example.org/article",
            official_page_reviewed=False
        )
        result = evaluate(self.profile, [rule])
        self.assertEqual(result["criteria"][0]["status"], "unknown")

    def test_no_criteria_does_not_mean_eligible(self):
        result = evaluate(self.profile, [])
        self.assertEqual(result["summary"], "no_verified_requirements")

    def test_noncash_program_can_be_strategically_unsuitable(self):
        self.assertEqual(strategic_fit(self.profile, "matching capital", True), "not_a_strategic_fit")
        self.assertEqual(strategic_fit(self.profile, "matching capital", False), "potential_fit")

    def test_unverified_instrument_does_not_create_a_mismatch(self):
        self.assertEqual(strategic_fit(self.profile, None, False), "unknown")

    def test_profile_preferences_enter_discovery_query(self):
        query = search_query(self.profile.discovery, date(2026, 12, 12))
        self.assertIn("training-only", query)

    def test_unsupported_criterion_is_unknown(self):
        result = evaluate(
            self.profile,
            [ReviewedCriterion("age_of_founder", "18", "https://funder.example.org", True)]
        )
        self.assertEqual(result["criteria"][0]["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
