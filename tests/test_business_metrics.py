import unittest

import pandas as pd

from app import get_overview_kpis
from src.analysis_resolver import build_available_concepts
from src.business_catalog import (
    is_monetary_profit_column,
    is_rate_like_column,
)
from src.business_metrics import (
    build_business_metrics,
    build_numeric_metric_group,
)
from src.profiler import build_profile


def make_profile(columns):
    return {
        "meaningful_numeric_columns": list(columns),
        "numeric_columns": list(columns),
    }


class ProfitClassificationTests(unittest.TestCase):
    def test_monetary_profit_columns_are_recognized(self):
        for column in (
            "Profit",
            "Profit Amount",
            "Net Profit",
            "Gross Profit",
            "Total Profit",
            "ProfitValue",
            "operating_profit"
        ):
            self.assertTrue(is_monetary_profit_column(column), column)

    def test_margin_and_rate_columns_are_not_monetary_profit(self):
        for column in (
            "Margin",
            "Margin %",
            "Profit Margin",
            "Profit Margin %",
            "Profit Rate",
            "Profitability",
            "Profitability %",
            "Gross Margin",
            "Net Margin",
            "Margin Rate"
        ):
            self.assertFalse(is_monetary_profit_column(column), column)

    def test_rate_like_columns_are_detected(self):
        for column in (
            "Margin",
            "Margin %",
            "Profit Margin",
            "Profit Rate",
            "Profitability",
            "Discount %",
            "Sales Ratio"
        ):
            self.assertTrue(is_rate_like_column(column), column)

        for column in ("Revenue", "Profit", "Amount", "Sales", "Profit Amount"):
            self.assertFalse(is_rate_like_column(column), column)


class ProfitSemanticMetricTests(unittest.TestCase):
    def test_valid_profit_column_is_identified_as_profit(self):
        df = pd.DataFrame({
            "Revenue": [100.0, 200.0],
            "Profit": [25.0, 35.0],
            "Quantity": [1, 2]
        })

        metrics = build_business_metrics(make_profile(df.columns), df)

        self.assertEqual(
            metrics["profitability"]["columns"],
            ["Profit"]
        )
        self.assertEqual(
            metrics["profitability"]["metrics_by_column"]["Profit"]["total"],
            60.0
        )
        self.assertEqual(
            metrics["sales"]["metrics_by_column"]["Revenue"]["total"],
            300.0
        )

    def test_margin_percentage_columns_are_not_summed_as_total_profit(self):
        df = pd.DataFrame({
            "Revenue": [100.0, 200.0],
            "Profit Margin": [0.2, 0.3],
            "Margin %": [0.1, 0.15],
            "Profitability": [0.5, 0.5],
            "Profit Rate": [0.1, 0.1],
            "Profit": [10.0, 20.0]
        })

        metrics = build_business_metrics(make_profile(df.columns), df)

        self.assertEqual(
            metrics["profitability"]["columns"],
            ["Profit"]
        )
        self.assertEqual(
            list(metrics["profitability"]["metrics_by_column"]),
            ["Profit"]
        )
        self.assertEqual(
            metrics["profitability"]["metrics_by_column"]["Profit"]["total"],
            30.0
        )

    def test_margin_only_dataset_does_not_invent_profit(self):
        df = pd.DataFrame({
            "Revenue": [100.0, 200.0],
            "Margin %": [0.5, 0.6]
        })

        metrics = build_business_metrics(make_profile(df.columns), df)

        self.assertFalse(metrics["profitability"]["available"])
        self.assertEqual(metrics["profitability"]["metrics_by_column"], {})
        self.assertFalse(metrics["margin"]["available"])

    def test_profit_amount_is_not_double_classified_as_revenue(self):
        df = pd.DataFrame({
            "Profit Amount": [10.0, 20.0],
            "Revenue": [100.0, 200.0],
            "Sales": [300.0, 400.0]
        })

        metrics = build_business_metrics(make_profile(df.columns), df)

        self.assertEqual(
            metrics["profitability"]["columns"],
            ["Profit Amount"]
        )
        self.assertNotIn("Profit Amount", metrics["sales"]["columns"])
        self.assertEqual(
            metrics["sales"]["columns"],
            ["Revenue", "Sales"]
        )
        self.assertEqual(
            metrics["sales"]["metrics_by_column"]["Revenue"]["total"],
            300.0
        )

    def test_plain_sales_amount_behavior_continues_to_work(self):
        df = pd.DataFrame({
            "Amount": [10.0, 20.0],
            "Profit": [3.0, 4.0]
        })

        metrics = build_business_metrics(make_profile(df.columns), df)

        self.assertEqual(metrics["sales"]["columns"], ["Amount"])
        self.assertEqual(
            metrics["sales"]["metrics_by_column"]["Amount"]["total"],
            30.0
        )
        self.assertEqual(
            metrics["profitability"]["metrics_by_column"]["Profit"]["total"],
            7.0
        )
        self.assertEqual(metrics["margin"]["margin_percentage"], 23.33)

    def test_legacy_metric_group_builder_still_resolves_keyword_columns(self):
        df = pd.DataFrame({
            "Revenue": [100.0, 200.0],
            "Profit": [10.0, 20.0]
        })

        sales_group = build_numeric_metric_group(
            make_profile(df.columns),
            df,
            ["sales", "sale", "revenue", "amount"]
        )

        self.assertEqual(
            sales_group["metrics_by_column"]["Revenue"]["total"],
            300.0
        )


class DerivedMarginTests(unittest.TestCase):
    def test_valid_profit_and_revenue_produce_deterministic_margin(self):
        df = pd.DataFrame({
            "Revenue": [1000.0, 1000.0],
            "Profit": [250.0, 250.0]
        })

        metrics = build_business_metrics(make_profile(df.columns), df)
        margin = metrics["margin"]

        self.assertTrue(margin["available"])
        self.assertEqual(margin["margin_percentage"], 25.0)
        self.assertEqual(margin["profit_column"], "Profit")
        self.assertEqual(margin["revenue_column"], "Revenue")

    def test_margin_is_derived_from_validated_profit_only(self):
        df = pd.DataFrame({
            "Revenue": [100.0, 200.0],
            "Margin %": [0.5, 0.6],
            "Profit": [10.0, 20.0]
        })

        margin = build_business_metrics(make_profile(df.columns), df)["margin"]

        self.assertTrue(margin["available"])
        self.assertEqual(margin["margin_percentage"], 10.0)
        self.assertEqual(margin["profit_column"], "Profit")

    def test_margin_unavailable_when_revenue_is_zero(self):
        df = pd.DataFrame({
            "Revenue": [0.0, 0.0],
            "Profit": [10.0, 20.0]
        })

        margin = build_business_metrics(make_profile(df.columns), df)["margin"]

        self.assertFalse(margin["available"])
        self.assertIsNone(margin["margin_percentage"])
        self.assertIn("zero", margin["reason"].lower())

    def test_margin_unavailable_without_profit_column(self):
        df = pd.DataFrame({
            "Revenue": [100.0, 200.0]
        })

        margin = build_business_metrics(make_profile(df.columns), df)["margin"]

        self.assertFalse(margin["available"])
        self.assertIsNone(margin["margin_percentage"])

    def test_margin_unavailable_without_revenue_column(self):
        df = pd.DataFrame({
            "Profit": [10.0, 20.0]
        })

        margin = build_business_metrics(make_profile(df.columns), df)["margin"]

        self.assertFalse(margin["available"])
        self.assertIsNone(margin["margin_percentage"])


class OverviewKpiRegressionTests(unittest.TestCase):
    def test_overview_uses_validated_profit_instead_of_rate_column(self):
        df = pd.DataFrame({
            "Revenue": [1000.0, 1500.0],
            "Profit": [200.0, 300.0],
            "Margin %": [0.2, 0.2]
        })

        metrics = build_business_metrics(make_profile(df.columns), df)
        kpis = get_overview_kpis({"rows": 2, "business_metrics": metrics})
        labels = {kpi["label"]: kpi["value"] for kpi in kpis}

        self.assertEqual(labels.get("Revenue"), "2,500.00")
        self.assertEqual(labels.get("Profit"), "500.00")

    def test_huge_rate_column_is_never_reported_as_total_profit(self):
        # A rate column whose sum is very large (mirrors the 4.47B scenario)
        # must not become total Profit.
        df = pd.DataFrame({
            "Revenue": [100.0, 100.0, 100.0, 100.0],
            "Profit Margin": [
                1_118_562_499.0,
                1_118_562_499.0,
                1_118_562_499.0,
                1_118_562_499.0
            ]
        })

        metrics = build_business_metrics(make_profile(df.columns), df)
        kpis = get_overview_kpis({"rows": 4, "business_metrics": metrics})

        self.assertFalse(metrics["profitability"]["available"])
        self.assertNotIn("Profit", [kpi["label"] for kpi in kpis])

    def test_full_pipeline_profile_uses_validated_profit_and_margin(self):
        df = pd.DataFrame({
            "Order ID": list(range(1, 6)),
            "Date": [
                "2024-01-05",
                "2024-02-12",
                "2024-03-21",
                "2024-04-02",
                "2024-05-14"
            ],
            "Category": ["A", "B", "A", "C", "B"],
            "Revenue": [120.0, 340.0, 210.0, 95.0, 175.0],
            "Profit": [30.0, 85.0, 40.0, 12.0, 25.0],
            "Margin %": [0.1, 0.2, 0.15, 0.05, 0.1]
        })

        profile = build_profile(df)
        metrics = profile["business_metrics"]

        self.assertEqual(
            list(metrics["profitability"]["metrics_by_column"]),
            ["Profit"]
        )
        self.assertEqual(
            metrics["profitability"]["metrics_by_column"]["Profit"]["total"],
            192.0
        )
        self.assertNotIn("Margin %", metrics["sales"]["metrics_by_column"])
        self.assertEqual(
            metrics["sales"]["metrics_by_column"]["Revenue"]["total"],
            940.0
        )
        self.assertEqual(metrics["margin"]["margin_percentage"], 20.43)

        kpis = get_overview_kpis({"rows": 5, "business_metrics": metrics})
        labels = {kpi["label"]: kpi["value"] for kpi in kpis}
        self.assertEqual(labels.get("Revenue"), "940.00")
        self.assertEqual(labels.get("Profit"), "192.00")


class AnalysisConceptRegressionTests(unittest.TestCase):
    def test_profit_amount_is_reserved_to_profitability_concept(self):
        profile = make_profile(
            ["Profit Amount", "Revenue", "Sales", "Quantity"]
        )

        concepts = build_available_concepts(profile)

        self.assertEqual(
            concepts["metrics"]["profitability"],
            ["Profit Amount"]
        )
        self.assertNotIn("Profit Amount", concepts["metrics"]["sales"])
        self.assertEqual(
            concepts["metrics"]["sales"],
            ["Revenue", "Sales"]
        )
        self.assertEqual(
            concepts["metrics"]["quantity"],
            ["Quantity"]
        )

    def test_rate_columns_are_not_resolved_as_sales_metrics(self):
        profile = make_profile(["Sales Margin", "Revenue"])

        concepts = build_available_concepts(profile)

        self.assertNotIn("profitability", concepts["metrics"])
        self.assertEqual(concepts["metrics"]["sales"], ["Revenue"])


class AiContextBoundaryTests(unittest.TestCase):
    def test_ai_context_ignores_derived_margin_group(self):
        from src.ai.context_builder import build_ai_context
        from src.business_knowledge import build_business_knowledge

        profile = {
            "business_diagnosis": {
                "dataset_type": "transactional_sales_dataset"
            },
            "business_metrics": {
                "sales": {
                    "metrics_by_column": {
                        "Revenue": {"total": 300.0, "average": 150.0, "count": 2}
                    }
                },
                "profitability": {
                    "metrics_by_column": {
                        "Profit": {"total": 60.0, "average": 30.0, "count": 2}
                    }
                },
                "margin": {
                    "available": True,
                    "margin_percentage": 20.0,
                    "profit_column": "Profit",
                    "revenue_column": "Revenue",
                    "reason": None
                },
                "customers": {},
                "data_quality": {
                    "null_count": 0,
                    "null_percentage": 0.0,
                    "duplicate_count": 0
                }
            }
        }

        knowledge = build_business_knowledge(profile)
        context = build_ai_context(knowledge)

        self.assertIn("Revenue", context)
        self.assertIn("Profit", context)
        self.assertNotIn("margin_percentage", context)


if __name__ == "__main__":
    unittest.main()