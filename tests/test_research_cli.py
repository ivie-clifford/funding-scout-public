"""Local runner safety tests; never execute provider calls."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))

from research_cli import load_profile, main, parser


PROFILE = Path(__file__).resolve().parents[1] / "examples" / "ghana-fintech-profile.json"


class ResearchCliTests(unittest.TestCase):
    def test_example_profile_preserves_founder_currency_and_unknowns(self):
        profile = load_profile(str(PROFILE))
        self.assertEqual(profile.funding_target.currency, "USD")
        self.assertEqual(str(profile.funding_target.value), "500000")
        self.assertIsNone(profile.constraints.repayment_capacity)

    def test_live_execution_requires_explicit_flag_before_credentials(self):
        self.assertEqual(main(["--profile", str(PROFILE)]), 2)

    def test_revised_research_ceilings_are_cli_defaults(self):
        args = parser().parse_args(["--profile", str(PROFILE)])
        self.assertEqual(
            (args.max_model_calls, args.max_search_calls, args.max_followup_search_calls,
             args.max_extract_calls, args.max_results, args.max_candidates,
             args.max_extracted_sources, args.max_execution_seconds),
            (3, 6, 2, 3, 3, 12, 6, 255),
        )


if __name__ == "__main__":
    unittest.main()
