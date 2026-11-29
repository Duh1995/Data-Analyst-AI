import os
import unittest
from unittest.mock import patch

import pandas as pd

from app import (
    build_executive_brief,
    get_health_display,
    get_product_kpis,
    get_profitability_chart_warning,
    get_profitability_kpis,
    get_profitability_reliability_warning,
)
from src.ai.context_builder import build_ai_context
from src.ai.conversation_manager import ConversationManager
from src.ai.providers.mock_provider import MockProvider
from src.ai.prompt_builder import build_messages
from src.executive_action_planner import build_executive_action_plan
from src.profiler import build_profile
from src.qa import answer_question


class NoCallProvider:
    def generate_response(self, messages):
        raise AssertionError("Deterministic Business Knowledge should answer this question.")


def profile_for(sales, profit, **extra):
    data = {"Sales": sales, "Profit": profit}
    data.update(extra)
    return build_profile(pd.DataFrame(data))


class ProfitabilityReliabilityTests(unittest.TestCase):
    def test_positive_average_with_material_anomaly_is_not_healthy(self):
        profile = profile_for([100, 100], [20, 250])
        reliability = profile["business_metrics"]["profitability_reliability"]
        health = profile["business_health"]["profitability"]
        self.assertEqual(reliability["anomaly_row_count"], 1)
        self.assertEqual(health["status"], "attention")
        self.assertEqual(health["reliability"], "unreliable")
        self.assertIn("absolute Profit above Sales", health["reason"])

    def test_ordinary_negative_profit_remains_valid(self):
        profile = profile_for([100, 100], [-20, 30])
        reliability = profile["business_metrics"]["profitability_reliability"]
        self.assertEqual(reliability["anomaly_row_count"], 0)
        self.assertEqual(profile["business_metrics"]["profitability"]["metrics_by_column"]["Profit"]["total"], 10)
        self.assertEqual(profile["business_health"]["profitability"]["status"], "healthy")

    def test_warning_is_consistent_in_health_brief_and_ai_context(self):
        profile = profile_for([100, 100], [20, 250])
        reason = profile["business_health"]["profitability"]["reason"]
        context = build_ai_context(profile["business_knowledge"], plan_name="free")
        brief = build_executive_brief(profile, plan_name="free")
        warning = get_profitability_reliability_warning(profile)
        _, overview_status, overview_reason, _ = get_health_display(
            "profitability", profile["business_health"]["profitability"]
        )
        self.assertIn(reason, context)
        self.assertIn(reason, brief)
        self.assertIn("unreliable", context)
        self.assertIn("Profitability: attention.", brief)
        self.assertIn("Profit (unreliable)", brief)
        self.assertIn("Margin (derived; unreliable)", brief)
        self.assertEqual(overview_status, "Needs Attention")
        self.assertEqual(overview_reason, reason)
        self.assertIn("1 of 2 eligible rows", warning)
        self.assertIn("unreliable", warning)

    def test_customers_and_products_share_business_health_warning(self):
        profile = profile_for(
            [100, 100], [20, 250],
            **{"Customer Segment": ["Consumer", "Home Office"], "Product Category": ["Furniture", "Technology"]}
        )
        customers_warning = get_profitability_reliability_warning(profile)
        products_warning = get_profitability_reliability_warning(profile)
        self.assertEqual(customers_warning, products_warning)
        self.assertIn("unreliable", customers_warning)

    def test_profitability_dependent_kpis_and_charts_are_labelled(self):
        profile = profile_for(
            [100, 100], [20, 250],
            **{"Product Category": ["Furniture", "Technology"]}
        )
        profitability_support = [item["supporting_text"] for item in get_profitability_kpis(profile)]
        product_support = [item["supporting_text"] for item in get_product_kpis(profile)]
        self.assertTrue(any("Unreliable calculation" in str(value) for value in profitability_support))
        self.assertTrue(any("Unreliable calculation" in str(value) for value in product_support))

        product_analysis = {
            "id": "profitability_by_product_category",
            "matched_concepts": {"metrics": {"profitability": ["Profit"]}},
        }
        customer_analysis = {
            "id": "profitability_by_customer_segment",
            "matched_concepts": {"metrics": {"profitability": ["Profit"]}},
        }
        self.assertEqual(
            get_profitability_chart_warning(profile, product_analysis),
            get_profitability_chart_warning(profile, customer_analysis),
        )
        self.assertIn("do not interpret", get_profitability_chart_warning(profile, product_analysis))

    def test_revenue_metrics_are_not_marked_unreliable(self):
        profile = profile_for([100, 100], [20, 250])
        kpis = get_profitability_kpis(profile)
        revenue = next(item for item in kpis if item["label"] == "Revenue")
        self.assertNotIn("Unreliable", revenue["supporting_text"])

    def test_profitability_recommendations_are_qualified_and_sales_recommendations_preserved(self):
        profile = build_profile(pd.DataFrame({
            "Order ID": ["a", "b", "c", "d"],
            "Sales": [10, 10, 20, 30],
            "Profit": [20, -30, 2, -1],
            "Product Category": ["Furniture", "Furniture", "Technology", "Technology"],
            "Segment": ["Consumer", "Consumer", "Home Office", "Home Office"],
            "Discount": [0.1, 0.2, 0.1, 0.2],
        }))
        insights = {item["analysis_id"]: item for item in profile["business_insights"]}
        self.assertIn("unreliable", insights["profitability_by_product_category"]["finding"])
        self.assertIn("Validate the Profit and Sales data", insights["profitability_by_product_category"]["recommendation"])
        self.assertIn("recorded segment sales and customer counts", insights["sales_by_customer_segment"]["recommendation"])
        self.assertIn("validated profitability information", insights["sales_by_product_category"]["recommendation"])

        actions = build_executive_action_plan({
            "summary": {"dataset_type": "transactional_sales_dataset"},
            "health": {"profitability": {"reliability": "unreliable"}},
            "insights": [
                {"analysis_id": "profitability_by_product_category", "supporting_metrics": {"Furniture": "Profit: -20"}},
                {"analysis_id": "discount_vs_profitability", "supporting_metrics": {}},
                {"analysis_id": "sales_by_customer_segment", "supporting_metrics": {"Consumer": "Sales: 20"}},
            ],
            "priorities": [],
            "advanced_retail_insights": [
                {"analysis_id": "discount_effectiveness", "metrics": {"effectiveness": "negative"}},
                {"analysis_id": "product_dependency", "metrics": {"dependency_level": "high", "dependency_name": "Technology"}},
            ],
        })
        titles = [action["title"] for action in actions]
        self.assertNotIn("Improve Furniture profitability", titles)
        self.assertNotIn("Review discount policy evidence", titles)
        self.assertIn("Review customer segment differences", titles)
        self.assertIn("Reduce dependency on a single product", titles)
        segment_action = next(action for action in actions if action["title"] == "Review customer segment differences")
        self.assertIn("recorded segment sales", segment_action["recommended_action"])
        self.assertNotIn("profitability", segment_action["recommended_action"].lower())

    def test_rule_excludes_nonpositive_sales_but_keeps_negative_profit_values(self):
        profile = profile_for([0, -10, 100], [-500, 500, -20])
        reliability = profile["business_metrics"]["profitability_reliability"]
        self.assertEqual(reliability["checked_row_count"], 1)
        self.assertEqual(reliability["anomaly_row_count"], 0)

    def test_absence_of_positive_sales_rows_is_insufficiently_validated(self):
        profile = profile_for([0, -10], [500, -20])
        self.assertEqual(
            profile["business_health"]["profitability"]["reliability"],
            "insufficiently_validated",
        )


class AssistantRoutingTests(unittest.TestCase):
    def setUp(self):
        self.profile = build_profile(pd.DataFrame({
            "Sales": [100, 100],
            "Profit": [20, 250],
            "Order ID": ["O1", "O2"],
            "Customer Name": ["A", "B"],
            "Category": ["Furniture", "Technology"],
        }))

    def ask(self, question, manager=None):
        return answer_question(
            question, self.profile, conversation_manager=manager,
            provider=NoCallProvider()
        )

    def test_distinct_questions_get_relevant_business_knowledge_answers(self):
        with patch.dict(os.environ, {"INSIGHTFLOW_PLAN": "free"}):
            revenue = self.ask("What is total revenue?")
            profit = self.ask("What is total profit?")
            margin = self.ask("What is the profit margin?")
            orders = self.ask("How many orders?")
            customers = self.ask("How many customers?")
        self.assertIn("Revenue total: 200", revenue)
        self.assertIn("Profit total: 270", profit)
        self.assertIn("Derived Margin:", margin)
        self.assertIn("Distinct orders: 2", orders)
        self.assertIn("Distinct customers: 2", customers)
        self.assertEqual(len({revenue, profit, margin, orders, customers}), 5)

    def test_mock_router_prefers_category_request_to_generic_profit_intent(self):
        self.assertEqual(
            MockProvider().detect_intent("Which product category has the lowest profit?"),
            "product_category_performance",
        )

    def test_missing_metric_is_explicit(self):
        profile = build_profile(pd.DataFrame({"Sales": [10, 20]}))
        answer = answer_question("What is total profit?", profile, provider=NoCallProvider())
        self.assertIn("unavailable", answer.lower())

    def test_anomaly_cause_question_separates_evidence_from_unknown_cause(self):
        answer = self.ask("Why is profit so high compared with sales?")
        self.assertIn("1 of 2", answer)
        self.assertIn("does not establish its cause", answer)

    def test_reliability_question_gets_concise_direct_answer_without_unrelated_evidence(self):
        answer = self.ask("Why is profitability unreliable?")
        self.assertIn("1 of 2 eligible rows (50.0%)", answer)
        self.assertIn("absolute margin above 100%", answer)
        self.assertIn("does not establish why", answer)
        self.assertNotIn("Furniture", answer)
        self.assertNotIn("discount", answer.lower())
        self.assertEqual(
            MockProvider().detect_intent("Why is profitability unreliable?"),
            "profitability_reliability",
        )
        provider_answer = MockProvider().generate_response(build_messages(
            build_ai_context(self.profile["business_knowledge"], plan_name="free"),
            [],
            "Why is profitability unreliable?",
        ))
        self.assertIn("1 of 2 eligible rows (50.0%)", provider_answer)
        self.assertNotIn("Furniture", provider_answer)
        self.assertNotIn("discount", provider_answer.lower())

    def test_followup_uses_prior_user_question_not_prior_ai_claim(self):
        manager = ConversationManager()
        manager.add_interaction("What is total profit?", "Untrusted prior assistant value: 999999.")
        answer = self.ask("Why?", manager)
        self.assertIn("do not establish its cause", answer)
        self.assertNotIn("999999", answer)

    def test_free_pro_boundary_and_provider_errors_remain_intact(self):
        with patch.dict(os.environ, {"INSIGHTFLOW_PLAN": "free"}):
            blocked = answer_question(
                "Show me the Pareto analysis", self.profile,
                provider=NoCallProvider()
            )
        self.assertIn("not available on the current plan", blocked)

        class ErrorProvider:
            def generate_response(self, messages):
                raise RuntimeError("provider unavailable")

        # Broad questions still use the configured provider and recover cleanly.
        failed = answer_question(
            "Tell me a strategic story about performance.", self.profile,
            provider=ErrorProvider()
        )
        self.assertIn("could not complete", failed)


if __name__ == "__main__":
    unittest.main()
