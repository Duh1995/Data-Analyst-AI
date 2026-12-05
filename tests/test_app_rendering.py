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
    def test_dataset_identity_uses_name_type_and_content_digest(self):
        from app import get_dataset_identity
        from io import BytesIO

        first = BytesIO(b"Revenue\n10\n")
        first.name = "same.csv"
        second = BytesIO(b"Revenue\n20\n")
        second.name = "same.csv"
        first_identity, _ = get_dataset_identity(first)
        second_identity, _ = get_dataset_identity(second)
        self.assertEqual(len(b"Revenue\n10\n"), len(b"Revenue\n20\n"))
        self.assertNotEqual(first_identity, second_identity)
        self.assertIn("same.csv|csv|", first_identity)

    def test_custom_chart_keys_are_distinct_from_standard_chart_keys(self):
        from app import get_chart_key

        standard = get_chart_key("plotly", "dataset", "sales", "revenue")
        custom = get_chart_key("plotly", "dataset", "custom_sales", "revenue")
        self.assertNotEqual(standard, custom)
        self.assertEqual(custom, get_chart_key("plotly", "dataset", "custom_sales", "revenue"))

    def test_session_reuses_profile_and_replacement_invalidates_it(self):
        with patch.dict(
            os.environ,
            {"INSIGHTFLOW_PLAN": "pro", "INSIGHTFLOW_AI_PROVIDER": "mock", "INSIGHTFLOW_DEVELOPER_MODE": ""},
        ):
            app = AppTest.from_file("app.py").run(timeout=60)
            app.file_uploader[0].set_value(("same.csv", SAMPLE_CSV, "text/csv"))
            app.run(timeout=60)
            cached = app.session_state["active_dataset"]
            profile = cached["profile"]
            app.radio[0].set_value("Sales").run(timeout=60)
            self.assertIs(app.session_state["active_dataset"]["profile"], profile)

            replacement = SAMPLE_CSV.replace(b",100,110,20,", b",100,110,21,")
            app.file_uploader[0].set_value(("same.csv", replacement, "text/csv"))
            app.run(timeout=60)
            self.assertNotEqual(app.session_state["active_dataset"]["identity"], cached["identity"])
            self.assertNotEqual(app.session_state["active_dataset"]["profile"], profile)

    def test_uploaded_datasets_are_session_isolated(self):
        with patch.dict(os.environ, {"INSIGHTFLOW_PLAN": "pro", "INSIGHTFLOW_AI_PROVIDER": "mock"}):
            first = AppTest.from_file("app.py").run(timeout=60)
            second = AppTest.from_file("app.py").run(timeout=60)
            first.file_uploader[0].set_value(("sample.csv", SAMPLE_CSV, "text/csv"))
            first.run(timeout=60)
            self.assertNotIn("active_dataset", second.session_state)

    def test_change_dataset_clears_dataset_state_and_shows_upload_screen(self):
        from src.ai.conversation_manager import ConversationManager

        with patch.dict(os.environ, {"INSIGHTFLOW_PLAN": "pro", "INSIGHTFLOW_AI_PROVIDER": "mock"}):
            app = AppTest.from_file("app.py").run(timeout=60)
            app.file_uploader[0].set_value(("sample.csv", SAMPLE_CSV, "text/csv"))
            app.run(timeout=60)
            previous_identity = app.session_state["active_dataset"]["identity"]

            overview_conversation = ConversationManager()
            overview_conversation.add_interaction("Old question", "Old answer")
            page_conversation = ConversationManager()
            page_conversation.add_interaction("Old page question", "Old page answer")
            app.session_state["ai_conversation_manager"] = overview_conversation
            app.session_state["sales_ai_conversation_manager"] = page_conversation
            app.session_state["sales_custom_metric"] = "Revenue"
            app.session_state["theme_preference"] = "dark"
            app.session_state["ai_questions_used"] = 1
            datasets_used = list(app.session_state["datasets_used"])

            next(button for button in app.button if button.label == "Change dataset").click().run(timeout=60)

            self.assertNotIn("active_dataset", app.session_state)
            self.assertNotIn("ai_conversation_manager", app.session_state)
            self.assertNotIn("sales_ai_conversation_manager", app.session_state)
            self.assertNotIn("sales_custom_metric", app.session_state)
            self.assertEqual(app.session_state["theme_preference"], "dark")
            self.assertEqual(app.session_state["datasets_used"], datasets_used)
            self.assertEqual(app.session_state["ai_questions_used"], 1)
            self.assertTrue(any("Currently optimized for" in item.value for item in app.markdown))
            self.assertEqual(len(app.file_uploader), 1)

            replacement = SAMPLE_CSV.replace(b",100,110,20,", b",100,110,21,")
            app.file_uploader[0].set_value(("replacement.csv", replacement, "text/csv"))
            app.run(timeout=60)
            self.assertIn("active_dataset", app.session_state)
            self.assertNotEqual(app.session_state["active_dataset"]["identity"], previous_identity)
            self.assertEqual(app.session_state["ai_questions_used"], 1)
            self.assertEqual(list(app.exception), [])

    def test_free_ai_question_limit_survives_dataset_change_and_navigation(self):
        with patch.dict(
            os.environ,
            {
                "INSIGHTFLOW_PLAN": "free",
                "INSIGHTFLOW_AI_PROVIDER": "mock",
                "INSIGHTFLOW_FREE_AI_QUESTION_LIMIT": "1",
            },
        ):
            app = AppTest.from_file("app.py").run(timeout=60)
            app.file_uploader[0].set_value(("first.csv", SAMPLE_CSV, "text/csv"))
            app.run(timeout=60)
            self.assertEqual(app.session_state["ai_questions_used"], 0)

            next(widget for widget in app.text_input if widget.key == "ai_question").set_value("Summarize my business.")
            next(button for button in app.button if button.label == "Ask InsightFlow").click().run(timeout=60)
            self.assertEqual(app.session_state["ai_questions_used"], 1)

            app.radio[0].set_value("Sales").run(timeout=60)
            self.assertEqual(app.session_state["ai_questions_used"], 1)
            next(button for button in app.button if button.label == "Change dataset").click().run(timeout=60)
            self.assertEqual(app.session_state["ai_questions_used"], 1)

            replacement = SAMPLE_CSV.replace(b",100,110,20,", b",100,110,21,")
            app.file_uploader[0].set_value(("second.csv", replacement, "text/csv"))
            app.run(timeout=60)
            self.assertEqual(app.session_state["ai_questions_used"], 1)
            app.radio[0].set_value("Overview").run(timeout=60)
            self.assertEqual(app.session_state["ai_questions_used"], 1)

            next(widget for widget in app.text_input if widget.key == "ai_question").set_value("Summarize the new business.")
            next(button for button in app.button if button.label == "Ask InsightFlow").click().run(timeout=60)
            self.assertEqual(app.session_state["ai_questions_used"], 1)
            self.assertTrue(
                any("Free plan AI question limit has been reached" in item.value for item in app.info)
            )
            self.assertEqual(list(app.exception), [])

    def test_ai_context_stays_bound_to_the_cached_profile(self):
        from src.ai.context_builder import build_ai_context

        with patch.dict(os.environ, {"INSIGHTFLOW_PLAN": "pro", "INSIGHTFLOW_AI_PROVIDER": "mock"}):
            app = AppTest.from_file("app.py").run(timeout=60)
            app.file_uploader[0].set_value(("sample.csv", SAMPLE_CSV, "text/csv"))
            app.run(timeout=60)
            profile = app.session_state["active_dataset"]["profile"]
            before = build_ai_context(profile["business_knowledge"], plan_name="pro")
            app.radio[0].set_value("Products").run(timeout=60)
            after_profile = app.session_state["active_dataset"]["profile"]
            after = build_ai_context(after_profile["business_knowledge"], plan_name="pro")
            self.assertIs(profile, after_profile)
            self.assertEqual(before, after)

    def test_custom_chart_submission_renders_without_duplicate_element_ids(self):
        with patch.dict(os.environ, {"INSIGHTFLOW_PLAN": "pro", "INSIGHTFLOW_AI_PROVIDER": "mock"}):
            app = AppTest.from_file("app.py").run(timeout=60)
            app.file_uploader[0].set_value(("sample.csv", SAMPLE_CSV, "text/csv"))
            app.run(timeout=60)
            app.radio[0].set_value("Sales").run(timeout=60)
            next(button for button in app.button if button.label == "Create analysis").click().run(timeout=60)
            self.assertEqual(list(app.exception), [])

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
