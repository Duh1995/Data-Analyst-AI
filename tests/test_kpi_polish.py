import unittest

from app import (
    get_customer_kpis,
    get_product_kpis,
    get_profitability_kpis,
    get_sales_kpis,
)


class SalesKpiTests(unittest.TestCase):
    def test_sales_kpis_keep_revenue_and_fall_back_to_records(self):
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

        kpis = get_sales_kpis(profile)
        labels = [kpi["label"] for kpi in kpis]

        self.assertEqual(labels[0], "Revenue")
        self.assertEqual(kpis[0]["value"], "1,000")
        self.assertIn("Sales records", labels)

    def test_sales_kpis_use_valid_order_semantics_for_orders_and_aov(self):
        profile = {
            "rows": 10,
            "business_metrics": {
                "sales": {
                    "metrics_by_column": {
                        "Revenue": {"total": 1000, "count": 10}
                    }
                },
                "orders": {
                    "distinct_counts": {"Order ID": 4}
                }
            }
        }

        kpis = get_sales_kpis(profile)
        labels = [kpi["label"] for kpi in kpis]

        self.assertEqual(
            labels,
            ["Revenue", "Orders", "Average Order Value"]
        )
        self.assertEqual(kpis[1]["value"], "4")
        self.assertEqual(kpis[2]["value"], "250.00")

    def test_sales_kpis_no_order_semantics_do_not_claim_orders_or_aov(self):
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

        kpis = get_sales_kpis(profile)
        labels = [kpi["label"] for kpi in kpis]

        self.assertNotIn("Orders", labels)
        self.assertNotIn("Average Order Value", labels)
        self.assertEqual(labels[2], "Average Revenue per Record")
        self.assertEqual(kpis[2]["value"], "100.00")


class ProfitabilityKpiTests(unittest.TestCase):
    def make_profile(self, margin=None):
        profile = {
            "rows": 6,
            "business_metrics": {
                "sales": {
                    "metrics_by_column": {
                        "Revenue": {"total": 400, "count": 6}
                    }
                },
                "profitability": {
                    "metrics_by_column": {
                        "Profit": {"total": 100}
                    }
                }
            }
        }
        if margin is not None:
            profile["business_metrics"]["margin"] = margin
        return profile

    def test_profitability_kpis_show_profit_revenue_and_derived_margin(self):
        profile = self.make_profile(margin={
            "available": True,
            "margin_percentage": 25.0,
            "profit_column": "Profit",
            "revenue_column": "Revenue",
            "reason": None
        })

        kpis = get_profitability_kpis(profile)
        labels = [kpi["label"] for kpi in kpis]

        self.assertEqual(labels, ["Profit", "Revenue", "Margin"])
        self.assertEqual(kpis[0]["value"], "100")
        self.assertEqual(kpis[1]["value"], "400")
        self.assertEqual(kpis[2]["value"], "25.00%")

    def test_profitability_margin_absent_when_derived_metric_invalid(self):
        profile = self.make_profile(margin={
            "available": False,
            "margin_percentage": None,
            "profit_column": "Profit",
            "revenue_column": "Revenue",
            "reason": "Revenue total is zero, so Margin cannot be derived."
        })

        kpis = get_profitability_kpis(profile)
        labels = [kpi["label"] for kpi in kpis]

        self.assertEqual(labels[0], "Profit")
        self.assertEqual(labels[1], "Revenue")
        self.assertNotIn("Margin", labels)

    def test_profitability_margin_absent_when_no_derived_group(self):
        kpis = get_profitability_kpis(self.make_profile())
        labels = [kpi["label"] for kpi in kpis]

        self.assertNotIn("Margin", labels)


class CustomerKpiTests(unittest.TestCase):
    def test_customer_kpis_revenue_per_customer_with_valid_semantics(self):
        profile = {
            "rows": 5,
            "business_metrics": {
                "sales": {
                    "metrics_by_column": {
                        "Revenue": {"total": 900, "count": 5}
                    }
                },
                "customers": {
                    "unique_counts": {"Customer ID": 3}
                }
            }
        }

        kpis = get_customer_kpis(profile)
        labels = [kpi["label"] for kpi in kpis]

        self.assertEqual(
            labels,
            ["Total Customers", "Revenue", "Revenue per Customer"]
        )
        self.assertEqual(kpis[0]["value"], "3")
        self.assertEqual(kpis[2]["value"], "300.00")

    def test_customer_kpis_do_not_invent_revenue_per_customer(self):
        profile = {
            "rows": 5,
            "business_metrics": {
                "sales": {
                    "metrics_by_column": {
                        "Revenue": {"total": 900, "count": 5}
                    }
                }
            }
        }

        labels = [kpi["label"] for kpi in get_customer_kpis(profile)]
        self.assertNotIn("Revenue per Customer", labels)


class ProductKpiTests(unittest.TestCase):
    def test_product_kpis_remain_category_level(self):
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
                },
                "profitability": {
                    "metrics_by_column": {
                        "Profit": {"total": 60}
                    }
                }
            }
        }

        kpis = get_product_kpis(profile)
        labels = [kpi["label"] for kpi in kpis]

        self.assertEqual(labels, ["Product categories", "Revenue", "Profit"])
        self.assertEqual(kpis[0]["value"], "3")

    def test_product_kpis_do_not_expose_advanced_or_sku_level_claims(self):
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
            "advanced_retail_insights": [
                {
                    "title": "Revenue Concentration",
                    "metrics": {"top_value": 300}
                }
            ]
        }

        labels = [kpi["label"] for kpi in get_product_kpis(profile)]

        self.assertIn("Product categories", labels)
        self.assertNotIn("Top category revenue", labels)
        self.assertNotIn("SKU", labels)


if __name__ == "__main__":
    unittest.main()