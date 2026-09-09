import unittest

from app import build_executive_brief
from src.ai.context_builder import build_ai_context
from src.business_knowledge import build_business_knowledge
from src.executive_action_planner import (
    build_executive_action_plan,
    get_visible_executive_action_plan
)


ADVANCED_FEATURE = "advanced_retail_intelligence_full"


class TrustBoundaryTests(unittest.TestCase):
    def test_free_hides_advanced_actions_while_retaining_basic_actions(self):
        actions = [
            {"title": "Review profitability", "required_feature": None},
            {"title": "Reduce dependency", "required_feature": ADVANCED_FEATURE}
        ]

        self.assertEqual(
            [action["title"] for action in get_visible_executive_action_plan(actions, "free")],
            ["Review profitability"]
        )
        self.assertEqual(
            [action["title"] for action in get_visible_executive_action_plan(actions, "pro")],
            ["Review profitability", "Reduce dependency"]
        )

    def test_free_business_knowledge_and_brief_exclude_advanced_content(self):
        profile = {
            "business_diagnosis": {"dataset_type": "transactional_sales_dataset"},
            "advanced_retail_insights": [{
                "title": "Product Dependency",
                "findings": ["Hidden dependency"]
            }],
            "executive_action_plan": [{
                "title": "Reduce dependency",
                "required_feature": ADVANCED_FEATURE
            }]
        }

        free_knowledge = build_business_knowledge(profile, "free")
        free_brief = build_executive_brief(profile, "free")
        pro_brief = build_executive_brief(profile, "pro")

        self.assertEqual(free_knowledge["advanced_retail_insights"], [])
        self.assertEqual(free_knowledge["executive_action_plan"], [])
        self.assertNotIn("Product Dependency", free_brief)
        self.assertNotIn("Reduce dependency", free_brief)
        self.assertIn("Product Dependency", pro_brief)

    def test_free_ai_context_excludes_advanced_derived_actions(self):
        profile = {
            "business_diagnosis": {"dataset_type": "transactional_sales_dataset"},
            "advanced_retail_insights": [],
            "executive_action_plan": [{
                "title": "Reduce dependency",
                "business_problem": "A product dependency is high.",
                "recommended_action": "Strengthen secondary categories.",
                "required_feature": ADVANCED_FEATURE
            }]
        }

        free_context = build_ai_context(build_business_knowledge(profile, "free"), plan_name="free")
        pro_context = build_ai_context(build_business_knowledge(profile, "pro"), plan_name="pro")

        self.assertNotIn("Reduce dependency", free_context)
        self.assertIn("Reduce dependency", pro_context)

    def test_strongest_market_does_not_create_investment_action(self):
        knowledge = {
            "summary": {"dataset_type": "transactional_sales_dataset"},
            "insights": [{
                "title": "Strongest Market",
                "finding": "England is the highest-revenue geography.",
                "supporting_metrics": {"England": "Sales: 273,921", "Sales Share": "3.5%"}
            }],
            "advanced_retail_insights": [],
            "priorities": []
        }

        actions = build_executive_action_plan(knowledge)
        self.assertFalse(any("investment" in action["title"].lower() for action in actions))


if __name__ == "__main__":
    unittest.main()
