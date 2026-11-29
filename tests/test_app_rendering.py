import os
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


SAMPLE_CSV = (
    "Order ID,Customer ID,Order Date,Product Category,Country,Revenue,Sales,Profit,Margin %,Discount %\n"
    "A,C1,2025-01-01,Tech,Portugal,100,110,20,0.2,0.1\n"
    "A,C1,2025-02-01,Office,Spain,80,85,-5,-0.05,0.2\n"
    "B,C2,2025-03-01,Tech,Portugal,120,130,30,0.25,0.0\n"
    "C,C3,2025-04-01,Office,France,50,55,-10,-0.2,0.3\n"
).encode("utf-8")

UNRELIABLE_PROFIT_CSV = (
    "Order ID,Customer ID,Order Date,Product Category,Segment,Revenue,Sales,Profit,Discount\n"
    "A,C1,2025-01-01,Furniture,Consumer,100,100,250,0.1\n"
    "B,C2,2025-02-01,Furniture,Consumer,100,100,-20,0.2\n"
    "C,C3,2025-03-01,Technology,Home Office,100,100,30,0.0\n"
    "D,C4,2025-04-01,Technology,Home Office,100,100,40,0.0\n"
).encode("utf-8")


class AppRenderingTests(unittest.TestCase):
    def test_free_and_pro_pages_render_without_application_errors(self):
        for plan in ("free", "pro"):
            with self.subTest(plan=plan), patch.dict(
                os.environ,
                {
                    "INSIGHTFLOW_PLAN": plan,
                    "INSIGHTFLOW_AI_PROVIDER": "mock",
                    "INSIGHTFLOW_DEVELOPER_MODE": "",
                },
            ):
                app = AppTest.from_file("app.py").run(timeout=60)
                app.file_uploader[0].set_value(
                    ("sample.csv", SAMPLE_CSV, "text/csv")
                )
                app.run(timeout=60)
                self.assertEqual(list(app.exception), [])
                self.assertEqual(list(app.error), [])
                self.assertEqual(len(app.metric), 4)

                for area in ("Sales", "Profitability", "Customers", "Products"):
                    app.radio[0].set_value(area).run(timeout=60)
                    self.assertEqual(list(app.exception), [], area)
                    self.assertEqual(list(app.error), [], area)

                self.assertFalse(any("Developer Debug" in item.label for item in app.expander))

    def test_profitability_warning_is_visible_on_customers_and_products(self):
        with patch.dict(
            os.environ,
            {"INSIGHTFLOW_PLAN": "free", "INSIGHTFLOW_AI_PROVIDER": "mock", "INSIGHTFLOW_DEVELOPER_MODE": ""},
        ):
            app = AppTest.from_file("app.py").run(timeout=60)
            app.file_uploader[0].set_value(
                ("unreliable.csv", UNRELIABLE_PROFIT_CSV, "text/csv")
            )
            app.run(timeout=60)
            for area in ("Customers", "Products"):
                app.radio[0].set_value(area).run(timeout=60)
                warnings = [item.value for item in app.warning]
                self.assertTrue(
                    any("Profitability interpretation is unreliable" in value for value in warnings),
                    area,
                )
                self.assertEqual(list(app.exception), [], area)


if __name__ == "__main__":
    unittest.main()
