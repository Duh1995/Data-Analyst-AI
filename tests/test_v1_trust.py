import io
import unittest

import pandas as pd
from openpyxl import Workbook

from app import get_products_insight, get_sales_insight
from src.advanced_retail_insights import build_pareto_analysis
from src.ai.context_builder import build_ai_context
from src.business_insights import build_market_insights, build_profitability_risk_insight
from src.business_metrics import build_business_metrics
from src.charts import (
    aggregate_metric_by_category,
    aggregate_metric_by_date,
    create_scatter_chart,
)
from src.data_loader import DataLoadingError, load_data
from src.profiler import build_profile
from src.qa import answer_question
from src.ai.conversation_manager import ConversationManager


class Upload(io.BytesIO):
    def __init__(self, name, payload):
        super().__init__(payload)
        self.name = name


class CanonicalMetricTests(unittest.TestCase):
    def test_revenue_and_profit_have_one_canonical_source(self):
        df = pd.DataFrame({
            "Sales": [100, 200],
            "Revenue": [90, 190],
            "Profit Amount": [10, -5],
            "Profit Margin": [0.1, -0.02],
            "Discount %": [0.0, 0.2],
            "Order ID": ["A", "B"],
            "Customer ID": ["C1", "C2"],
            "Category": ["X", "Y"],
        })
        profile = build_profile(df)
        metrics = profile["business_metrics"]
        selection = metrics["semantic_selection"]

        self.assertEqual(selection["metrics"]["sales"]["column"], "Revenue")
        self.assertEqual(selection["metrics"]["profitability"]["column"], "Profit Amount")
        self.assertEqual(metrics["sales"]["selected_column"], "Revenue")
        self.assertEqual(metrics["profitability"]["selected_column"], "Profit Amount")
        self.assertEqual(metrics["margin"]["revenue_column"], "Revenue")
        self.assertEqual(metrics["margin"]["profit_column"], "Profit Amount")
        for analysis in profile["available_analyses"]:
            if analysis.get("id") == "sales_by_product_category" and analysis["available"]:
                self.assertEqual(analysis["matched_concepts"]["metrics"]["sales"], ["Revenue"])

    def test_generic_amount_is_flagged_for_confirmation(self):
        df = pd.DataFrame({"Amount": [10, 25]})
        metrics = build_business_metrics({
            "meaningful_numeric_columns": ["Amount"],
            "numeric_columns": ["Amount"],
        }, df)
        selection = metrics["semantic_selection"]["metrics"]["sales"]
        self.assertEqual(selection["column"], "Amount")
        self.assertEqual(selection["status"], "provisional")
        self.assertIn("confirm", selection["reason"])

    def test_customer_segment_is_not_counted_as_customer_identifier(self):
        df = pd.DataFrame({
            "Revenue": [1, 2],
            "Customer Segment": ["Retail", "Wholesale"],
        })
        metrics = build_profile(df)["business_metrics"]
        self.assertFalse(metrics["customers"]["available"])
        self.assertEqual(metrics["customers"]["unique_counts"], {})

    def test_blank_identifiers_are_excluded(self):
        df = pd.DataFrame({
            "Revenue": [1, 2, 3, 4],
            "Order ID": ["A", "A", " ", None],
            "Customer ID": ["C", "C", " ", None],
        })
        metrics = build_profile(df)["business_metrics"]
        self.assertEqual(metrics["orders"]["distinct_counts"], {"Order ID": 1})
        self.assertEqual(metrics["customers"]["unique_counts"], {"Customer ID": 1})

    def test_margin_uses_rows_with_both_inputs_and_blocks_nonpositive_revenue(self):
        df = pd.DataFrame({
            "Revenue": [100.0, None, 100.0],
            "Profit": [20.0, 500.0, -10.0],
        })
        metrics = build_business_metrics({
            "meaningful_numeric_columns": list(df.columns),
            "numeric_columns": list(df.columns),
        }, df)
        self.assertEqual(metrics["margin"]["matched_row_count"], 2)
        self.assertEqual(metrics["margin"]["margin_percentage"], 5.0)

        negative = pd.DataFrame({"Revenue": [-10.0], "Profit": [5.0]})
        negative_metrics = build_business_metrics({
            "meaningful_numeric_columns": list(negative.columns),
            "numeric_columns": list(negative.columns),
        }, negative)
        self.assertFalse(negative_metrics["margin"]["available"])

    def test_nonfinite_values_are_not_included_in_metric_totals(self):
        df = pd.DataFrame({"Revenue": [100.0, float("inf"), 50.0]})
        metrics = build_business_metrics({
            "meaningful_numeric_columns": ["Revenue"],
            "numeric_columns": ["Revenue"],
        }, df)
        self.assertEqual(metrics["sales"]["metrics_by_column"]["Revenue"]["total"], 150.0)

    def test_business_health_uses_the_canonical_metric_only(self):
        df = pd.DataFrame({"Revenue": [10.0, 20.0], "Sales": [-100.0, 20.0]})
        profile = build_profile(df)
        self.assertEqual(
            profile["business_metrics"]["sales"]["selected_column"], "Revenue"
        )
        self.assertEqual(profile["business_health"]["sales"]["status"], "healthy")


class InsightTrustTests(unittest.TestCase):
    def test_market_share_uses_only_rows_with_reported_dimension(self):
        df = pd.DataFrame({
            "Region": ["England", "France", None],
            "Revenue": [90.0, 10.0, 900.0],
        })
        insights = build_market_insights(df, "Region", "Revenue", {})
        self.assertEqual(insights[0]["analysis_id"], "sales_by_geography")
        self.assertEqual(insights[0]["business_area"], "Sales")
        self.assertIn("90.0%", insights[0]["finding"])
        self.assertNotIn("primary revenue driver", insights[0]["finding"])
        self.assertNotIn("materially", insights[1]["finding"])

    def test_market_ties_and_negative_sales_do_not_create_rank_claims(self):
        tied = pd.DataFrame({"Region": ["A", "B"], "Revenue": [10, 10]})
        negative = pd.DataFrame({"Region": ["A", "B"], "Revenue": [20, -5]})
        self.assertEqual(build_market_insights(tied, "Region", "Revenue", {}), [])
        self.assertEqual(build_market_insights(negative, "Region", "Revenue", {}), [])

    def test_product_profit_risk_requires_an_actual_loss(self):
        positive = pd.DataFrame({"Category": ["A", "B"], "Profit": [5, 2]})
        loss = pd.DataFrame({"Category": ["A", "B"], "Profit": [5, -2]})
        self.assertIsNone(build_profitability_risk_insight(positive, "Category", "Profit"))
        self.assertEqual(
            build_profitability_risk_insight(loss, "Category", "Profit")["analysis_id"],
            "profitability_by_product_category",
        )

    def test_products_page_does_not_select_geography_insights(self):
        insights = [
            {"business_area": "Sales", "analysis_id": "sales_by_geography"},
            {"business_area": "Products", "analysis_id": "sales_by_product_category"},
        ]
        self.assertEqual(get_products_insight(insights), insights[1])
        self.assertEqual(get_sales_insight(insights), insights[0])

    def test_negative_values_suppress_pareto_claims(self):
        grouped = pd.Series([20, -5], index=["A", "B"])
        self.assertIsNone(build_pareto_analysis(grouped, "category", "sales"))


class ChartAndUploadTests(unittest.TestCase):
    def test_category_chart_keeps_top_categories_and_groups_remainder(self):
        df = pd.DataFrame({"Category": [f"C{i}" for i in range(15)], "Revenue": list(range(15))})
        chart_df = aggregate_metric_by_category(df, "Category", "Revenue")
        self.assertEqual(len(chart_df), 12)
        self.assertEqual(chart_df["Revenue"].sum(), df["Revenue"].sum())
        self.assertIn("Other categories", chart_df["Category"].values)

    def test_long_date_ranges_are_aggregated_monthly(self):
        df = pd.DataFrame({
            "Date": pd.date_range("2024-01-01", periods=180, freq="D"),
            "Revenue": [1] * 180,
        })
        chart_df = aggregate_metric_by_date(df, "Date", "Revenue")
        self.assertLessEqual(len(chart_df), 7)
        self.assertEqual(chart_df["Revenue"].sum(), 180)

    def test_dense_scatter_is_aggregated(self):
        df = pd.DataFrame({"Discount": range(2000), "Profit": range(2000)})
        figure = create_scatter_chart(df, "Discount", "Profit")
        self.assertLessEqual(len(figure.data[0].x), 20)

    def test_duplicate_csv_headers_get_actionable_error(self):
        with self.assertRaisesRegex(DataLoadingError, "duplicate column names"):
            load_data(Upload("data.csv", b"Revenue,revenue\n10,20\n"))

    def test_duplicate_excel_headers_get_actionable_error(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Revenue", "revenue"])
        sheet.append([10, 20])
        payload = io.BytesIO()
        workbook.save(payload)
        with self.assertRaisesRegex(DataLoadingError, "duplicate column names"):
            load_data(Upload("data.xlsx", payload.getvalue()))

    def test_valid_csv_loads_and_keeps_rows(self):
        df = load_data(Upload("data.csv", b"Revenue,Region\n10,North\n"))
        self.assertEqual(df.shape, (1, 2))

    def test_empty_and_unsupported_uploads_get_clear_errors(self):
        with self.assertRaisesRegex(DataLoadingError, "no data rows"):
            load_data(Upload("empty.csv", b"Revenue\n"))
        with self.assertRaisesRegex(DataLoadingError, "Unsupported file type"):
            load_data(Upload("data.json", b"{}"))

    def test_ai_context_includes_only_selected_candidate_and_selection_note(self):
        df = pd.DataFrame({"Revenue": [10], "Sales": [100]})
        profile = build_profile(df)
        context = build_ai_context(profile["business_knowledge"], plan_name="free")
        self.assertIn("Selected sales source: Revenue", context)
        self.assertNotIn("sales - Sales: total 100", context)

    def test_ai_provider_failure_is_recoverable_and_not_saved_as_history(self):
        class FailingProvider:
            def generate_response(self, messages):
                raise RuntimeError("provider unavailable")

        manager = ConversationManager()
        profile = {"business_knowledge": {
            "summary": {"dataset_type": "transactional_sales_dataset"}
        }}
        answer = answer_question(
            "Summarize sales", profile,
            conversation_manager=manager,
            provider=FailingProvider(),
        )
        self.assertIn("deterministic business analysis is still available", answer)
        self.assertEqual(manager.get_history(), [])


if __name__ == "__main__":
    unittest.main()
