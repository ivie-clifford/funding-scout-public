"""Deep Research evidence and evaluation tests; no network access."""
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))

from evidence_policy import quote_is_supported, validate_claim_with_reason
from evidence_processing import clean_evidence_text
from model_gateway import MockModelGateway
from research_contracts import FounderProfile, Money, SourceEvidence
from research_engine import ResearchEngine, source_id_for_url
from research_providers import MockTavilyProvider
from source_quality import classify_engagement_mode, classify_page_role, classify_source, rank_candidates


TODAY = date(2026, 12, 14)


class PlanningAndSelectionTests(unittest.TestCase):
    def test_overloaded_lane_is_replaced_by_distinct_preferred_routes(self):
        profile = FounderProfile(
            ("Exampleland",), "B2B software", "early revenue",
            funding_target=Money("500000", "USD", source="user_supplied"),
            preferred_instruments=("grant", "equity", "debt", "blended_finance"),
        )
        lanes = [
            {"lane_id": "grant", "purpose": "grant", "query": "broad grant search", "instruments": ["grant"]},
            {"lane_id": "mixed", "purpose": "mixed", "query": "equity debt 500k USD", "instruments": ["equity", "debt"]},
            {"lane_id": "blend", "purpose": "blend", "query": "blended facility", "instruments": ["blended_finance"]},
            {"lane_id": "advice", "purpose": "advice", "query": "accelerator advisory", "instruments": ["advisory"]},
        ]
        model = MockModelGateway({"plan": [{"lanes": lanes}]})
        provider = MockTavilyProvider(searches={}, pages={})

        result = ResearchEngine(model=model, provider=provider, today=TODAY).run(profile)

        instruments = [lane.instruments[0] for lane in result.brief.plan.lanes]
        self.assertEqual(set(instruments), set(profile.preferred_instruments))
        self.assertEqual(len(instruments), len(set(instruments)))
        self.assertTrue(all(len(lane.instruments) == 1 for lane in result.brief.plan.lanes))
        generated = " ".join(lane.query for lane in result.brief.plan.lanes if lane.lane_id.endswith("_route"))
        self.assertIn("500000", generated)
        self.assertIn("USD", generated)

    def test_followup_candidate_is_reserved_in_bounded_shortlist(self):
        candidates = [
            {"title": f"Initial {index}", "url": f"https://provider{index}.example/apply/call",
             "lane_id": f"lane{index}", "source_type": "official_candidate", "discovery_stage": "initial"}
            for index in range(6)
        ]
        followup = {"title": "Provider financing", "url": "https://provider.example/financing/product",
                    "lane_id": "lane0", "source_type": "provider_candidate", "discovery_stage": "followup"}
        candidates.append(followup)

        ranked = rank_candidates(candidates, limit=3)

        self.assertIn(followup["url"], {item["url"] for item in ranked})


class EvidenceProcessingTests(unittest.TestCase):
    def source(self, text):
        return SourceEvidence(
            "src", "Provider", "https://provider.example/financing/product",
            "provider_candidate", "possible", "unverified", text, TODAY,
            page_role="financing_product", engagement_mode="rolling_contact",
        )

    def test_cleanup_removes_images_and_navigation_but_preserves_body(self):
        raw = "![logo](data:image/svg+xml,abc)\n# Finance\nBody evidence.\n## Related posts\nNoise."
        cleaned = clean_evidence_text(raw)
        self.assertEqual(cleaned, "# Finance\nBody evidence.")

    def test_visible_markdown_and_unicode_variants_match_but_paraphrase_does_not(self):
        source = self.source("We provide **growth capital** — [contact our team](https://example.org/contact).")
        self.assertTrue(quote_is_supported("We provide growth capital - contact our team.", source))
        self.assertFalse(quote_is_supported("We offer loans to every applicant.", source))

    def test_us_dollar_marker_is_explicit_but_bare_dollar_is_not(self):
        supported = self.source("Financing starts at US$500,000.")
        ambiguous = self.source("Financing starts at $500,000.")
        raw = {"claim_id": "amount", "kind": "funding_amount",
               "value": {"value": "500000", "currency": "USD"},
               "source_id": "src", "quote": supported.retrieved_text}
        self.assertIsNotNone(validate_claim_with_reason(raw, {"src": supported})[0])
        raw["quote"] = ambiguous.retrieved_text
        self.assertEqual(
            validate_claim_with_reason(raw, {"src": ambiguous})[1],
            "unsupported_amount_or_currency",
        )


class CapitalRouteAndDiagnosticsTests(unittest.TestCase):
    def _run_route(self, url, title, text, analysis, instrument="equity"):
        query = "bounded provider route"
        model = MockModelGateway({
            "plan": [{"lanes": [{"lane_id": "route", "purpose": "capital route",
                                    "query": query, "instruments": [instrument]}]}],
            "analyze": [analysis],
        })
        provider = MockTavilyProvider(
            searches={query: [{"title": title, "url": url, "content": text}]},
            pages={url: {"url": url, "raw_content": text}},
        )
        profile = FounderProfile(("Exampleland",), "software", "early revenue",
                                 preferred_instruments=(instrument,))
        return ResearchEngine(model=model, provider=provider, today=TODAY).run(profile)

    def test_rolling_investor_engagement_is_a_lead_without_open_call_claim(self):
        url = "https://capital.example/investment-strategy"
        text = "Our investment strategy supports early-revenue software companies. Contact us to discuss investment."
        analysis = {"leads": [{"title": "Capital investor", "instrument": "equity", "claims": [{
            "claim_id": "route", "kind": "engagement_route", "value": "Contact the investor",
            "source_id": source_id_for_url(url), "quote": "Contact us to discuss investment.",
        }]}]}

        result = self._run_route(url, "Investment strategy and contact", text, analysis)

        self.assertEqual(len(result.brief.leads), 1)
        lead = result.brief.leads[0]
        self.assertEqual(lead.funding_route, "provider_mandate")
        self.assertEqual(lead.availability, "unknown")
        self.assertEqual(lead.authority_status, "unverified")
        self.assertEqual(result.brief.sources[0].official_source_likelihood, "possible")

    def test_intermediary_led_route_is_recognized_without_formal_application(self):
        url = "https://capital.example/funds/partner-network"
        text = "Our fund manager partner network refers suitable businesses to participating capital providers."
        analysis = {"leads": [{"title": "Partner network", "instrument": "blended_finance", "claims": [{
            "claim_id": "route", "kind": "engagement_route", "value": "Partner referral",
            "source_id": source_id_for_url(url), "quote": text,
        }]}]}

        result = self._run_route(url, "Fund manager partner network", text, analysis, "blended_finance")

        self.assertEqual(result.brief.sources[0].page_role, "intermediary_route")
        self.assertEqual(result.brief.sources[0].engagement_mode, "intermediary_led")
        self.assertEqual(result.brief.leads[0].engagement_mode, "intermediary_led")

    def test_diagnostics_separate_search_selection_extraction_and_claim_validation(self):
        url = "https://capital.example/financing/product"
        text = "Contact us to discuss financing."
        analysis = {"leads": [{"title": "Finance", "instrument": "debt", "claims": [{
            "claim_id": "bad", "kind": "engagement_route", "value": "Apply",
            "source_id": source_id_for_url(url), "quote": "Invented application route.",
        }]}]}

        result = self._run_route(url, "Financing product", text, analysis, "debt")

        categories = {item["category"] for item in result.diagnostics}
        self.assertTrue({"plan_validation", "search", "candidate_selection", "extraction", "claim_validation"} <= categories)
        rejected = [item for item in result.diagnostics if item["category"] == "claim_validation"]
        self.assertEqual(rejected[0]["reason"], "quote_mismatch")
        self.assertTrue(result.brief.candidate_dispositions)
        self.assertTrue(result.brief.strategy_recommendations)

    def test_page_role_and_authority_remain_separate(self):
        url = "https://unknown.example/financing/product"
        self.assertEqual(classify_source("Financing product", url), "provider_candidate")
        self.assertEqual(classify_page_role("Financing product", url), "financing_product")
        self.assertEqual(classify_engagement_mode("Financing product", url), "unknown")

    def test_generic_contact_page_cannot_support_a_funding_lead(self):
        url = "https://unknown.example/contact"
        text = "Contact us about general enquiries."
        analysis = {"leads": [{"title": "Unknown route", "instrument": "equity", "claims": [{
            "claim_id": "route", "kind": "engagement_route", "value": "Contact",
            "source_id": source_id_for_url(url), "quote": text,
        }]}]}

        result = self._run_route(url, "Contact us", text, analysis)

        self.assertEqual(result.brief.sources[0].page_role, "provider_contact")
        self.assertEqual(result.brief.leads, ())
        self.assertEqual(result.brief.claim_rejection_counts, {"insufficient_primary_evidence": 1})


if __name__ == "__main__":
    unittest.main()
