from src.domain_registry import is_supported_domain


def is_business_knowledge_supported(profile):
    dataset_type = (
        profile
        .get("business_diagnosis", {})
        .get("dataset_type")
    )

    return is_supported_domain(dataset_type)


def build_summary(profile):
    business_diagnosis = profile.get("business_diagnosis", {})

    return {
        "dataset_type": business_diagnosis.get("dataset_type"),
        "analysis_readiness": business_diagnosis.get("analysis_readiness"),
        "business_areas": business_diagnosis.get("business_areas", []),
        "warnings": business_diagnosis.get("warnings", [])
    }


def build_recommendations(profile):
    if not is_business_knowledge_supported(profile):
        return []

    if "business_recommendations" in profile:
        return profile.get("business_recommendations", [])

    recommendations = []

    for insight in profile.get("business_insights", []):
        recommendation = insight.get("recommendation")

        if not recommendation:
            continue

        recommendations.append({
            "title": insight.get("title"),
            "impact_category": insight.get("impact_category"),
            "recommendation": recommendation
        })

    return recommendations


def qualify_advanced_profitability(analyses, business_health):
    reliability = business_health.get("profitability", {}).get("reliability")
    if reliability not in {"unreliable", "insufficiently_validated"}:
        return analyses

    qualified = []
    for original in analyses:
        analysis = dict(original)
        metric = str(analysis.get("metric", "")).lower()
        analysis_id = str(analysis.get("analysis_id", "")).lower()
        title = str(analysis.get("title", "")).lower()
        if metric == "profit" or "discount_effectiveness" in analysis_id or "discount effectiveness" in title:
            findings = list(analysis.get("findings", []))
            findings.append(
                "Profitability is unreliable; do not treat this Profit-based comparison as validated or use it alone to change discount policy."
            )
            analysis["findings"] = findings
        qualified.append(analysis)
    return qualified


def build_business_knowledge(profile, plan_name=None):
    from src.executive_action_planner import get_visible_executive_action_plan
    from src.product_plan import has_plan_feature

    if not is_business_knowledge_supported(profile):
        return {
            "summary": build_summary(profile),
            "health": {},
            "insights": [],
            "advanced_retail_insights": [],
            "executive_action_plan": [],
            "recommendations": [],
            "priorities": [],
            "key_metrics": {}
        }

    return {
        "summary": build_summary(profile),
        "health": profile.get("business_health", {}),
        "insights": profile.get("business_insights", []),
        "advanced_retail_insights": qualify_advanced_profitability(
            (
                profile.get("advanced_retail_insights", [])
                if has_plan_feature("advanced_retail_intelligence_full", plan_name)
                else []
            ),
            profile.get("business_health", {})
        ),
        "executive_action_plan": get_visible_executive_action_plan(
            profile.get("executive_action_plan", []),
            plan_name
        ),
        "recommendations": build_recommendations(profile),
        "priorities": profile.get("executive_priorities", []),
        "key_metrics": profile.get("business_metrics", {})
    }
