import unittest

from app import (
    BUSINESS_AREA_CONFIG,
    format_business_health_reason,
    format_overview_value,
    get_executive_priority_display,
    get_overview_metric_label,
    get_overview_navigation_areas,
    get_overview_kpis,
    get_customer_analyses,
    get_customer_kpis,
    get_customer_advanced_analyses,
    get_product_analyses,
    get_product_advanced_analyses,
    get_product_kpis,
    get_product_page_analyses,
    get_product_scope_message,
    get_visible_advanced_retail_insights,
    get_profitability_analyses,
    get_profitability_kpis,
    get_sales_analyses,
    get_sales_kpis
)
from src.analysis_catalog import get_analysis_catalog
from src.product_plan import PRO_PLAN
from src.profiler import generate_insights


class OverviewKpiTests(unittest.TestCase):
    def test_business_area_navigation_has_shared_page_configuration(self):
        self.assertEqual(
            list(BUSINESS_AREA_CONFIG),
            ["Sales", "Profitability", "Customers", "Products"]
        )
        for config in BUSINESS_AREA_CONFIG.values():
            self.assertTrue(config["description"])

    def test_overview_navigation_reuses_the_business_area_configuration(self):
        self.assertEqual(
            get_overview_navigation_areas(),
            ["Sales", "Profitability", "Customers", "Products"]
        )

    def test_overview_uses_available_business_metrics(self):
        profile = {
            "rows": 12,
            "business_metrics": {
                "sales": {
                    "metrics_by_column": {
                        "Revenue": {"total": 1250.5}
                    }
                },
                "profitability": {
                    "metrics_by_column": {
                        "Profit": {"total": 320}
                    }
                },
                "customers": {
                    "unique_counts": {"Customer ID": 8}
                }
            }
        }

        self.assertEqual(
            get_overview_kpis(profile),
            [
                {"label": "Revenue", "value": "1,250.50", "context": "Revenue"},
                {"label": "Profit", "value": "320", "context": "Profit"},
                {"label": "Customers", "value": "8", "context": "Customer ID"},
                {"label": "Records", "value": "12", "context": "Dataset"}
            ]
        )

    def test_overview_falls_back_gracefully_for_incomplete_data(self):
        profile = {
            "rows": 3,
            "business_metrics": {
                "sales": {"metrics_by_column": {}}
            }
        }

        self.assertEqual(
            get_overview_kpis(profile),
            [{"label": "Records", "value": "3", "context": "Dataset"}]
        )

    def test_overview_preserves_profit_margin_and_revenue_metric_semantics(self):
        self.assertEqual(
            get_overview_metric_label("profitability", "Profit", None),
            "Profit"
        )
        self.assertEqual(
            get_overview_metric_label("profitability", "Margin", None),
            "Margin"
        )
        self.assertEqual(
            get_overview_metric_label("sales", "Revenue", "Sales"),
            "Revenue"
        )

    def test_overview_kpis_do_not_present_margin_as_profit(self):
        profile = {
            "rows": 4,
            "business_metrics": {
                "profitability": {
                    "metrics_by_column": {"Margin": {"total": 0.24}}
                }
            }
        }

        self.assertEqual(get_overview_kpis(profile)[0]["label"], "Margin")

    def test_overview_compacts_large_kpis_without_changing_small_values(self):
        self.assertEqual(format_overview_value(7_839_935.78, compact=True), "7.84M")
        self.assertEqual(format_overview_value(4_472_449_996, compact=True), "4.47B")
        self.assertEqual(format_overview_value(51_290, compact=True), "51,290")
        self.assertEqual(format_overview_value(795, compact=True), "795")

    def test_health_presentation_keeps_known_states_and_uses_business_language(self):
        self.assertEqual(
            format_business_health_reason(
                "Available sales metrics do not show negative averages."
            ),
            "Sales performance is currently showing no major negative signals."
        )
        self.assertEqual(
            format_business_health_reason("No major data quality issues were detected."),
            "No major data quality issues were detected."
        )

    def test_priority_display_excludes_ranking_metadata(self):
        priority = {
            "priority": 1,
            "title": "Sales by Geography",
            "business_value": "high",
            "reason": "high business value; basic complexity.",
            "preferred_chart": "bar"
        }

        displayed = get_executive_priority_display(priority)
        self.assertEqual(displayed, "#1 Sales by Geography")
        self.assertNotIn("business value", displayed)
        self.assertNotIn("Chart", displayed)

    def test_sales_kpis_use_deterministic_values_and_adaptive_fallbacks(self):
        profile = {
            "rows": 10,
            "business_metrics": {
                "sales": {
                    "metrics_by_column": {
                        "Revenue": {"total": 1000, "count": 10}
                    }
                }
            }
        }

        self.assertEqual(
            get_sales_kpis(profile),
            [
                {"label": "Revenue", "value": "1,000", "supporting_text": "Revenue"},
                {"label": "Sales records", "value": "10", "supporting_text": "Revenue"},
                {"label": "Average Revenue per Record", "value": "100.00", "supporting_text": "Revenue / sales records"}
            ]
        )

    def test_sales_analysis_selection_uses_only_available_priority_items(self):
        available = [
            {
                "id": "sales_over_time",
                "available": True,
                "matched_concepts": {"metrics": {}, "dimensions": {}}
            },
            {
                "id": "sales_by_geography",
                "available": False,
                "matched_concepts": {"metrics": {}, "dimensions": {}}
            }
        ]

        selected = get_sales_analyses(available, get_analysis_catalog())
        self.assertEqual([analysis["id"] for analysis in selected], ["sales_over_time"])

    def test_profitability_kpis_do_not_invent_missing_costs(self):
        profile = {
            "rows": 7,
            "business_metrics": {
                "profitability": {
                    "metrics_by_column": {
                        "Profit": {"total": 240}
                    }
                }
            }
        }

        kpis = get_profitability_kpis(profile)
        self.assertEqual(kpis[0]["label"], "Profit")
        self.assertEqual(kpis[0]["value"], "240")
        self.assertEqual(kpis[1]["label"], "Records")
        self.assertEqual(kpis[2]["value"], None)

    def test_profitability_margin_is_not_presented_as_profit(self):
        profile = {
            "rows": 4,
            "business_metrics": {
                "profitability": {
                    "metrics_by_column": {
                        "Margin": {"total": 0.24}
                    }
                }
            }
        }

        kpis = get_profitability_kpis(profile)
        labels = [kpi["label"] for kpi in kpis]
        self.assertNotIn("Profit", labels)
        self.assertNotIn("Margin", labels)

    def test_profitability_analysis_selection_is_limited_to_four_available_items(self):
        available = [
            {
                "id": analysis_id,
                "available": True,
                "matched_concepts": {"metrics": {}, "dimensions": {}}
            }
            for analysis_id in (
                "profitability_over_time",
                "profitability_by_product_category",
                "discount_vs_profitability",
                "profitability_by_geography",
                "profitability_by_customer_segment"
            )
        ]

        selected = get_profitability_analyses(available, get_analysis_catalog())
        self.assertEqual(len(selected), 4)
        self.assertNotIn(
            "profitability_by_customer_segment",
            [analysis["id"] for analysis in selected]
        )

    def test_customer_kpis_keep_unavailable_customer_value_explicit(self):
        profile = {
            "rows": 8,
            "business_metrics": {
                "customers": {
                    "unique_counts": {"Customer ID": 3}
                }
            }
        }

        kpis = get_customer_kpis(profile)
        self.assertEqual(kpis[0]["label"], "Total Customers")
        self.assertEqual(kpis[0]["value"], "3")
        self.assertEqual(kpis[1]["label"], "Records")
        self.assertIsNone(kpis[2]["value"])

    def test_customer_analysis_selection_excludes_unresolved_items(self):
        available = [
            {
                "id": "sales_by_customer_segment",
                "available": True,
                "matched_concepts": {"metrics": {}, "dimensions": {}}
            },
            {
                "id": "profitability_by_customer_segment",
                "available": False,
                "matched_concepts": {"metrics": {}, "dimensions": {}}
            }
        ]

        selected = get_customer_analyses(available, get_analysis_catalog())
        self.assertEqual(
            [analysis["id"] for analysis in selected],
            ["sales_by_customer_segment"]
        )

    def test_customer_advanced_surface_is_restricted_to_customer_intelligence(self):
        profile = {
            "advanced_retail_insights": [
                {"analysis_id": "customer_concentration"},
                {"analysis_id": "customer_dependency"},
                {"analysis_id": "product_dependency"}
            ]
        }

        self.assertEqual(
            [analysis["analysis_id"] for analysis in get_customer_advanced_analyses(profile, PRO_PLAN)],
            ["customer_concentration", "customer_dependency"]
        )

    def test_product_kpis_use_available_deterministic_values_only(self):
        profile = {
            "rows": 9,
            "cardinality": {"Category": 3},
            "available_analyses": [
                {
                    "id": "sales_by_product_category",
                    "available": True,
                    "matched_concepts": {
                        "metrics": {"sales": ["Revenue"]},
                        "dimensions": {"product_category": ["Category"]}
                    }
                }
            ],
            "business_metrics": {
                "sales": {
                    "metrics_by_column": {
                        "Revenue": {"total": 500, "count": 9}
                    }
                }
            },
            "advanced_retail_insights": []
        }

        kpis = get_product_kpis(profile)
        self.assertEqual(kpis[0]["label"], "Product categories")
        self.assertEqual(kpis[0]["value"], "3")
        self.assertEqual(kpis[1]["label"], "Revenue")
        self.assertEqual(kpis[2]["label"], "Records")

    def test_products_explain_category_level_scope(self):
        profile = {
            "available_analyses": [
                {"id": "sales_by_product_category", "available": True}
            ]
        }

        self.assertIn("product category", get_product_scope_message(profile).lower())

    def test_free_hides_advanced_retail_details_while_pro_keeps_them(self):
        profile = {
            "advanced_retail_insights": [{"title": "Product Dependency"}]
        }

        self.assertEqual(
            get_visible_advanced_retail_insights(profile, "free"),
            []
        )
        self.assertEqual(
            get_visible_advanced_retail_insights(profile, PRO_PLAN),
            profile["advanced_retail_insights"]
        )

    def test_profiler_user_facing_insights_are_not_mojibake(self):
        profile = {
            "rows": 2,
            "columns": 3,
            "null_count": 0,
            "possible_keys": [],
            "numeric_columns": ["Revenue"],
            "categorical_columns": ["Category"]
        }

        insights = " ".join(generate_insights(profile))

        self.assertNotIn("Ã", insights)
        self.assertIn("contém", insights)

    def test_product_analysis_selection_is_limited_to_supported_catalog_items(self):
        available = [
            {
                "id": analysis_id,
                "available": True,
                "matched_concepts": {"metrics": {}, "dimensions": {}}
            }
            for analysis_id in (
                "sales_by_product_category",
                "profitability_by_product_category",
                "quantity_by_product_category"
            )
        ]

        selected = get_product_analyses(available, get_analysis_catalog())
        self.assertEqual(
            [analysis["id"] for analysis in selected],
            [
                "sales_by_product_category",
                "profitability_by_product_category",
                "quantity_by_product_category"
            ]
        )

    def test_product_advanced_surface_excludes_customer_intelligence(self):
        profile = {
            "advanced_retail_insights": [
                {"analysis_id": "product_dependency", "title": "Product Dependency"},
                {"analysis_id": "customer_dependency", "title": "Customer Dependency"},
                {"analysis_id": "abc_product category_revenue", "title": "ABC Classification - Product Category Revenue"}
            ]
        }

        self.assertEqual(
            [analysis["analysis_id"] for analysis in get_product_advanced_analyses(profile, PRO_PLAN)],
            ["product_dependency", "abc_product category_revenue"]
        )

    def test_product_page_prioritizes_complementary_advanced_intelligence(self):
        profile = {
            "available_analyses": [
                {
                    "id": analysis_id,
                    "available": True,
                    "matched_concepts": {"metrics": {}, "dimensions": {}}
                }
                for analysis_id in (
                    "sales_by_product_category",
                    "profitability_by_product_category",
                    "quantity_by_product_category"
                )
            ],
            "advanced_retail_insights": [
                {"analysis_id": "product_dependency", "title": "Product Dependency", "findings": ["Dependency"]},
                {"analysis_id": "abc_product category_revenue", "title": "ABC Classification - Product Category Revenue", "findings": ["ABC"]},
                {"analysis_id": "revenue_concentration_product_category", "title": "Revenue Concentration", "findings": ["Concentration"]}
            ]
        }

        selected_catalog, selected_advanced = get_product_page_analyses(
            profile,
            get_analysis_catalog(),
            PRO_PLAN
        )
        self.assertEqual(
            [analysis["id"] for analysis in selected_catalog],
            ["sales_by_product_category", "profitability_by_product_category"]
        )
        self.assertEqual(
            [analysis["analysis_id"] for analysis in selected_advanced],
            [
                "product_dependency",
                "abc_product category_revenue"
            ]
        )


if __name__ == "__main__":
    unittest.main()
