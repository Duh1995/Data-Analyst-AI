import os
import unittest
from unittest.mock import patch

import pandas as pd

from app import (
    build_executive_brief,
    get_first_column_metric,
    get_first_profit_metric,
    get_customer_kpis,
    get_overview_kpis,
    get_product_kpis,
    get_profitability_kpis,
    get_sales_kpis,
)
from src.advanced_retail_insights import (
    build_discount_effectiveness,
    clean_grouped_data as clean_advanced_grouped_data,
)
from src.ai.conversation_manager import ConversationManager
from src.business_insights import (
    clean_grouped_data as clean_business_grouped_data,
    build_discount_impact_insight,
    build_market_insights,
)
from src.charts import aggregate_metric_by_category, create_scatter_chart
from src.profiler import build_profile
from src.qa import answer_question


def retail_knowledge(key_metrics=None, advanced=None):
    return {
        "summary": {"dataset_type": "transactional_sales_dataset"},
        "health": {}, "insights": [], "recommendations": [], "priorities": [],
        "executive_action_plan": [], "advanced_retail_insights": advanced or [],
        "key_metrics": key_metrics or {},
    }


class CaptureProvider:
    def __init__(self, response="Answer from current context.", error=None):
        self.response = response
        self.error = error
        self.messages = None

    def generate_response(self, messages):
        self.messages = messages
        if self.error:
            raise self.error
        return self.response


class CanonicalKpiAndBriefTests(unittest.TestCase):
    def test_executive_brief_shows_only_selected_sales_and_profit_sources(self):
        profile = build_profile(pd.DataFrame({
            "Revenue": [100, 200], "Sales": [90, 210], "Amount": [80, 220],
            "Profit": [10, 20], "Profit Margin": [0.1, 0.1],
        }))
        brief = build_executive_brief(profile, plan_name="free")
        self.assertIn("Revenue (Revenue): total 300.0", brief)
        self.assertIn("multiple matching fields", brief)
        self.assertIn("Profit (Profit): total 30.0", brief)
        self.assertNotIn("Sales - Sales:", brief)
        self.assertNotIn("Amount:", brief)
        self.assertNotIn("Profit Margin", brief)

    def test_selected_but_missing_source_never_falls_back_to_another_candidate(self):
        group = {
            "selected_column": "Revenue",
            "metrics_by_column": {
                "Revenue": {"total": float("nan"), "count": 0},
                "Sales": {"total": 900, "count": 3},
            },
        }
        self.assertEqual(get_first_column_metric(group, "total"), ("Revenue", None))
        profile = {"rows": 3, "business_metrics": {"sales": group}}
        self.assertNotIn("Revenue", [item["label"] for item in get_sales_kpis(profile)])
        self.assertNotIn("Revenue", [item["label"] for item in get_overview_kpis(profile)])
        self.assertNotIn("Revenue", [item["label"] for item in get_product_kpis(profile)])

    def test_selected_profit_source_is_not_replaced_when_invalid(self):
        group = {
            "selected_column": "Profit",
            "metrics_by_column": {
                "Profit": {"total": float("inf")},
                "Operating Profit": {"total": 60},
            },
        }
        self.assertEqual(get_first_profit_metric(group), ("Profit", None))
        profile = {"rows": 2, "business_metrics": {"profitability": group}}
        self.assertNotIn("Profit", [item["label"] for item in get_profitability_kpis(profile)])

    def test_customer_kpi_does_not_fall_back_from_selected_identifier(self):
        profile = {"business_metrics": {"customers": {
            "selected_column": "Customer ID",
            "unique_counts": {"Customer ID": None, "Customer Name": 99},
        }}}
        labels = [item["label"] for item in get_customer_kpis(profile)]
        self.assertNotIn("Total Customers", labels)


class FiniteInsightTests(unittest.TestCase):
    def test_market_aggregation_excludes_nan_and_both_infinities(self):
        df = pd.DataFrame({
            "Region": ["A", "A", "B", "B", "C"],
            "Revenue": [10.0, float("inf"), 5.0, float("-inf"), float("nan")],
        })
        insights = build_market_insights(df, "Region", "Revenue", {})
        self.assertEqual(len(insights), 2)
        self.assertIn("66.7%", insights[0]["finding"])

    def test_mixed_finite_market_values_use_only_valid_rows(self):
        df = pd.DataFrame({
            "Region": ["A", "A", "B", "B"],
            "Revenue": [90.0, float("inf"), 10.0, float("nan")],
        })
        insights = build_market_insights(df, "Region", "Revenue", {})
        self.assertEqual(len(insights), 2)
        self.assertIn("90.0%", insights[0]["finding"])

    def test_product_and_customer_grouping_keeps_finite_negative_totals_only(self):
        df = pd.DataFrame({
            "Category": ["A", "A", "B", "B", "C"],
            "Profit": [12.0, float("inf"), -4.0, float("-inf"), float("nan")],
        })
        for grouped in (
            clean_business_grouped_data(df, "Category", "Profit"),
            clean_advanced_grouped_data(df, "Category", "Profit"),
        ):
            self.assertEqual(float(grouped.loc["A"]), 12.0)
            self.assertEqual(float(grouped.loc["B"]), -4.0)
            self.assertNotIn("C", grouped.index)

    def test_discount_insights_and_advanced_analysis_ignore_non_finite_pairs(self):
        df = pd.DataFrame({
            "Discount": [0.0, 0.1, 0.2, 0.3, 0.4, float("inf")],
            "Profit": [10.0, 12.0, 8.0, -5.0, float("-inf"), 100.0],
        })
        insight = build_discount_impact_insight(df, "Discount", "Profit")
        advanced = build_discount_effectiveness(df, "Discount", "Profit")
        self.assertIsNotNone(insight)
        self.assertIsNotNone(advanced)
        self.assertNotIn("inf", str(insight).lower())
        self.assertNotIn("nan", str(advanced).lower())

    def test_discount_is_suppressed_when_finite_valid_pairs_are_insufficient(self):
        df = pd.DataFrame({
            "Discount": [0.0, 0.1, 0.2, 0.3],
            "Profit": [10.0, float("inf"), float("nan"), float("-inf")],
        })
        self.assertIsNone(build_discount_impact_insight(df, "Discount", "Profit"))
        self.assertIsNone(build_discount_effectiveness(df, "Discount", "Profit"))


class CategoryAndScatterTests(unittest.TestCase):
    def test_category_aggregation_preserves_negative_categories_and_total(self):
        categories = [f"C{i}" for i in range(14)]
        values = list(range(14, 0, -1))
        categories += ["Loss A", "Loss B"]
        values += [-30, -5]
        result = aggregate_metric_by_category(
            pd.DataFrame({"Category": categories, "Value": values}), "Category", "Value"
        )
        self.assertEqual(result["Value"].sum(), sum(values))
        self.assertEqual(result.set_index("Category").loc["Loss A", "Value"], -30)
        self.assertEqual(result.set_index("Category").loc["Loss B", "Value"], -5)

    def test_synthetic_remainder_label_cannot_collide_with_source_category(self):
        categories = [f"C{i}" for i in range(12)] + [
            "Other categories", "Other categories (grouped)", "Other categories (grouped 2)"
        ]
        values = list(range(20, 8, -1)) + [1, 1, 1]
        result = aggregate_metric_by_category(
            pd.DataFrame({"Category": categories, "Value": values}), "Category", "Value"
        )
        self.assertEqual(result["Value"].sum(), sum(values))
        labels = result["Category"].astype(str).tolist()
        self.assertIn("Other categories (grouped 3)", labels)
        self.assertEqual(len(labels), len(set(labels)))

    def test_aggregated_scatter_is_labelled_and_shows_spread_and_count(self):
        df = pd.DataFrame({"Discount": range(1000), "Profit": range(1000)})
        figure = create_scatter_chart(df, "Discount", "Profit")
        self.assertIn("aggregated means", figure.layout.title.text)
        self.assertIn("not individual records", figure.layout.title.text)
        self.assertIsNotNone(figure.data[0].error_y)
        self.assertIn("_point_count", figure.data[0].hovertemplate)


class AiFollowupGroundingTests(unittest.TestCase):
    def test_followup_keeps_prior_user_question_but_omits_prior_ai_claim(self):
        manager = ConversationManager()
        manager.add_interaction("Which category had the most sales?", "Unsupported value: 999999.")
        provider = CaptureProvider()
        knowledge = retail_knowledge({
            "sales": {"selected_column": "Revenue", "metrics_by_column": {"Revenue": {"total": 90}}},
            "semantic_selection": {"metrics": {"sales": {"available": True, "column": "Revenue"}}},
        })
        answer_question("Why that category?", {"business_knowledge": knowledge}, conversation_manager=manager, provider=provider)
        payload = "\n".join(message["content"] for message in provider.messages)
        self.assertIn("Which category had the most sales?", payload)
        self.assertNotIn("999999", payload)

    def test_missing_metric_request_returns_unavailable_without_calling_provider(self):
        provider = CaptureProvider()
        knowledge = retail_knowledge({
            "sales": {"selected_column": None, "metrics_by_column": {}},
            "semantic_selection": {"metrics": {"sales": {"available": False, "column": None}}},
        })
        answer = answer_question("What is revenue?", {"business_knowledge": knowledge}, provider=provider)
        self.assertIn("unavailable", answer)
        self.assertIsNone(provider.messages)

    def test_free_user_cannot_request_pro_only_analysis_from_context(self):
        provider = CaptureProvider()
        knowledge = retail_knowledge(advanced=[{"title": "Pareto", "findings": ["Top 3"]}])
        with patch.dict(os.environ, {"INSIGHTFLOW_PLAN": "free"}):
            answer = answer_question("Show me the Pareto analysis", {"business_knowledge": knowledge}, provider=provider)
        self.assertIn("not available on the current plan", answer)
        self.assertIsNone(provider.messages)
        self.assertNotIn("Top 3", answer)

    def test_provider_failure_during_followup_keeps_prior_user_context_only(self):
        manager = ConversationManager()
        manager.add_interaction("What were sales?", "Unsupported answer: $9,000,000.")
        provider = CaptureProvider(error=RuntimeError("provider error"))
        answer = answer_question(
            "Can you clarify?", {"business_knowledge": retail_knowledge()},
            conversation_manager=manager, provider=provider
        )
        self.assertIn("could not complete", answer)
        prompt_text = "\n".join(message["content"] for message in provider.messages)
        self.assertIn("What were sales?", prompt_text)
        self.assertNotIn("9,000,000", prompt_text)
        self.assertEqual(len(manager.get_history()), 2)


if __name__ == "__main__":
    unittest.main()
