"""Website API parity with the agent's funding intent and evidence rules.

Providers are mocked and programmes invented.
"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
import quick_scout_api as api  # noqa: E402

KENYA = "I'm looking for grants for a revenue-generating solar energy business in Kenya."
NIGERIA = ("Find grants and non-equity financing for a pre-revenue electric mobility business developing "
           "battery-swapping infrastructure in Nigeria. Exclude equity funding.")
V1_FIELDS = {"schema_version", "status", "result_kind", "message", "progress", "results", "next_steps", "context", "failure", "usage"}


def lead(title, content):
    slug = "".join(title.casefold().split())
    return {"title": title, "url": f"https://{slug}.example/apply?round=2027", "content": content}


def leads(sector, country):
    return [
        lead("Alpha Grant Programme", f"Alpha Grant Programme provides grants of up to $50,000 to {sector} businesses in {country}."),
        lead("Beta Loans", f"Beta Loans offers loans to {sector} businesses in {country}."),
        lead("Gamma Equity", f"Gamma Equity provides equity to {sector} businesses in {country}."),
        lead("Delta Advisory", f"Delta Advisory provides advisory services to {sector} companies in {country}."),
        lead("Epsilon Window", f"Epsilon Window offers financing for {sector} businesses in {country}."),
        lead("Zeta Window", f"Zeta Window supports {sector} businesses in {country} through grants, prizes and loans."),
        lead("Grants for Namibia", f"Grants for {sector} businesses in Namibia."),
    ]


# The checked funder list has its own tests; here only the live search is under test.
@patch("quick_scout_api._named_funder", lambda query: None)
@patch("quick_scout_api._funder_matches", lambda *args, **kwargs: [])
class WebsiteParityTests(unittest.TestCase):
    def ask(self, message, *turns, results=None):
        conversation = [{"role": "user" if i % 2 == 0 else "assistant", "content": turn} for i, turn in enumerate(turns)]
        self.provider = api.MockQuickScoutProvider([results if results is not None else leads("solar energy", "Kenya"), []])
        self.response = api.QuickScoutService(self.provider).execute({"message": message, "conversation": conversation})
        self.assertEqual(set(self.response), V1_FIELDS)
        self.assertEqual(self.response["schema_version"], "funding-scout.quick-scout.v1")
        self.assertLessEqual(self.provider.calls, 2)
        self.assertNotIn("**", self.response["message"])
        self.found = {item["title"].split()[0]: item for group in self.response["results"].values() for item in group}
        return self.response

    def test_kenya_solar_grants(self):
        response = self.ask(KENYA)
        self.assertEqual(set(self.found), {"Alpha", "Epsilon", "Zeta"})
        alpha = self.found["Alpha"]
        self.assertEqual((alpha["funding_types"], alpha["uncertainties"]), (["grant"], []))
        self.assertEqual(alpha["funding_type_label"], "Grant (stated in the source)")
        self.assertEqual(alpha["url"], "https://alphagrantprogramme.example/apply?round=2027")
        for field in ("source_type", "source_authority", "availability", "relevance_score", "relevance_summary", "evidence_notes"):
            self.assertIn(field, alpha)
        for name in ("Epsilon", "Zeta"):
            self.assertTrue(self.found[name]["uncertainties"])
        self.assertEqual(response["context"]["requested_funding_types"], ["grant"])
        self.assertFalse(response["context"]["strict_funding_types"])

    def test_nigeria_electric_mobility_reviewer_request(self):
        self.ask(NIGERIA, results=leads("electric mobility", "Nigeria"))
        self.assertIn("Alpha", self.found)
        self.assertFalse({"Gamma", "Delta", "Grants"} & set(self.found))
        self.assertEqual(self.found["Alpha"]["uncertainties"], [])

    def test_strict_request_keeps_only_a_specific_grant(self):
        response = self.ask("Grants only for a solar energy business operating in Kenya")
        self.assertEqual(set(self.found), {"Alpha"})
        self.assertTrue(response["context"]["strict_funding_types"])

    def test_preference_changes_from_resubmitted_turns(self):
        reply = self.ask(KENYA)["message"]
        self.ask("loans are fine too", KENYA, reply)
        self.assertTrue({"Alpha", "Beta"} <= set(self.found))
        self.assertNotIn("Gamma", self.found)
        self.ask("loans instead", KENYA, reply)
        self.assertIn("Beta", self.found)
        self.assertNotIn("Alpha", self.found)
        self.ask("any funding type", KENYA, reply, results=leads("solar energy", "Kenya")[:3])
        self.assertTrue({"Alpha", "Beta", "Gamma"} <= set(self.found))
        self.assertEqual(self.ask("maybe equity", KENYA, reply)["result_kind"], "clarification")
        self.assertEqual(self.provider.calls, 0)

    def test_clarification_accumulates_without_search_or_repeats(self):
        turns = ["I need funding"]
        for answer, absent in (("Pre-revenue", "its stage"), ("Kenya", "Which country"), ("Grants only", "any funding preference")):
            response = self.ask(answer, *turns)
            self.assertEqual((response["status"], self.provider.calls), ("needs_clarification", 0))
            self.assertNotIn(absent, response["message"])
            turns += [response["message"], answer]
        response = self.ask("solar energy", *turns)
        self.assertEqual(set(self.found), {"Alpha"})

    def test_long_assistant_replies_do_not_block_followups(self):
        self.ask("loans are fine too", KENYA, "x" * 5000 + " To widen this search, reply “any funding type”.")
        self.assertIn("Beta", self.found)

    def test_clean_evidence(self):
        raw = lead("Alpha Grant Programme", "# Alpha Grant Programme\nSave\nSee What AI Writes For You\nMenu | Home\n"
                   "Alpha Grant Programme provides grants of up to $50,000 to solar energy businesses in Kenya.\n"
                   "## Eligibility\nApplicants must be registered in Kenya.")
        response = self.ask(KENYA, results=[raw])
        text = json.dumps(response, ensure_ascii=False)
        for junk in ("# ", "See What AI", "Menu", "\"Save"):
            self.assertNotIn(junk, text)
        for fact in ("$50,000", "registered in Kenya", raw["url"]):
            self.assertIn(fact, text)

    def test_no_results_is_honest_and_not_broadened(self):
        response = self.ask(KENYA, results=leads("solar energy", "Kenya")[1:4])
        self.assertEqual((response["status"], response["result_kind"], self.found), ("completed", "empty", {}))
        self.assertIn("didn't find a useful source", response["message"])
        self.assertIn("looked only for grants", response["message"])


if __name__ == "__main__":
    unittest.main()
