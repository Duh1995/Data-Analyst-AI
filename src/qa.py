from src.ai.context_builder import build_ai_context
from src.ai.conversation_manager import ConversationManager
from src.ai.prompt_builder import build_messages
from src.ai.provider_registry import create_provider
from src.domain_registry import is_supported_domain
from src.product_plan import get_current_plan, has_plan_feature
import math
import re


METRIC_TERMS = {
    "sales": ("revenue", "sales", "turnover"),
    "profitability": ("profit", "profitability"),
    "margin": ("margin",),
    "orders": ("order count", "number of orders", "orders"),
    "customers": ("customer count", "number of customers", "customers"),
}
PRO_ONLY_TERMS = (
    "advanced retail", "advanced intelligence", "pareto", "abc classification", "abc analysis",
    "product dependency", "customer dependency", "revenue concentration",
    "customer segment concentration", "customer concentration", "product concentration",
)


def requested_missing_metric(question, business_knowledge):
    normalized = str(question).lower()
    if not re.search(r"\b(what|how much|show|give|provide|list|calculate|tell me)\b", normalized):
        return None
    metrics = business_knowledge.get("key_metrics", {})
    semantic = metrics.get("semantic_selection", {}).get("metrics", {})
    for concept, terms in METRIC_TERMS.items():
        if not any(re.search(rf"\b{re.escape(term)}\b", normalized) for term in terms):
            continue
        if concept == "margin":
            available = metrics.get("margin", {}).get("available", False)
        elif concept in {"orders", "customers"}:
            group = metrics.get(concept, {})
            values = group.get("distinct_counts" if concept == "orders" else "unique_counts", {})
            available = bool(values)
        else:
            group = metrics.get(concept, {})
            selection = semantic.get(concept, {})
            selected = group.get("selected_column", selection.get("column"))
            by_column = group.get("metrics_by_column", {})
            try:
                total = by_column.get(selected, {}).get("total")
                available = total is not None and math.isfinite(float(total))
            except (TypeError, ValueError, OverflowError):
                available = False
            if not by_column and selection:
                available = bool(selection.get("available") and selection.get("column"))
        if not available:
            return concept
    return None


def is_pro_only_request(question):
    normalized = str(question).lower()
    return (
        any(term in normalized for term in PRO_ONLY_TERMS)
        or bool(re.search(r"\b(abc|pareto|dependency)\b", normalized))
    )


def _format_number(value):
    try:
        number = float(value)
        if not math.isfinite(number):
            return None
        return f"{number:,.2f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError, OverflowError):
        return None


def _direct_business_answer(question, business_knowledge, conversation_manager):
    """Answer narrow metric/ranking questions from structured Business Knowledge."""
    normalized = str(question).lower().strip()
    is_followup = normalized in {"why", "why?", "explain that", "tell me more", "what do you mean"}
    if is_followup:
        prior_questions = [
            item.get("content", "") for item in conversation_manager.get_history()
            if item.get("role") == "user"
        ]
        if prior_questions:
            normalized = prior_questions[-1].lower()

    metrics = business_knowledge.get("key_metrics", {})
    health = business_knowledge.get("health", {}).get("profitability", {})
    reliability = metrics.get("profitability_reliability", {})
    if "profit" in normalized and any(
        term in normalized for term in ("unreliable", "reliability", "reliable", "validation")
    ):
        check = health.get("reliability_check", reliability)
        flagged = check.get("anomaly_row_count")
        eligible = check.get("checked_row_count")
        if flagged is None or eligible is None or eligible <= 0:
            return "Profitability reliability cannot be assessed from the available Business Knowledge."
        percentage = flagged / eligible * 100
        return (
            f"Profitability is marked unreliable because {flagged:,} of {eligible:,} eligible rows "
            f"({percentage:.1f}%) have absolute Profit greater than Sales. This implies an absolute margin above 100%; "
            "the dataset does not establish why these values occur."
        )

    unreliable_note = ""
    reliability_state = health.get("reliability")
    if reliability_state in {"unreliable", "insufficiently_validated"} or reliability.get("status") in {"unreliable", "insufficient_data"}:
        if reliability_state == "insufficiently_validated" or reliability.get("status") == "insufficient_data":
            unreliable_note = " Profitability interpretation is insufficiently validated: " + str(
                health.get("reason") or reliability.get("reason")
            )
        else:
            anomaly_count = reliability.get("anomaly_row_count", 0)
            checked_count = reliability.get("checked_row_count", 0)
            unreliable_note = (
                f" Reliability warning: {anomaly_count:,} of {checked_count:,} matched positive-Sales rows "
                "have absolute Profit above Sales (absolute margin above 100%); "
                "the cause is not established by these fields."
            )

    if is_followup and unreliable_note:
        if reliability_state == "insufficiently_validated":
            return unreliable_note.strip()
        anomaly_count = reliability.get("anomaly_row_count")
        checked_count = reliability.get("checked_row_count")
        return (
            f"Business Knowledge flags {anomaly_count:,} of {checked_count:,} matched rows with positive Sales because absolute Profit exceeds Sales. "
            "This describes the observed discrepancy; the available fields do not establish its cause."
        )

    if "profit" in normalized and any(term in normalized for term in ("why", "cause", "reason", "compared", "versus", "vs")) and any(term in normalized for term in ("sales", "revenue", "high", "large", "anomal", "cause")):
        anomaly_count = reliability.get("anomaly_row_count")
        checked_count = reliability.get("checked_row_count")
        if anomaly_count is not None:
            answer = (
                f"Business Knowledge flags {anomaly_count:,} of {checked_count:,} matched rows with positive Sales because absolute Profit exceeds Sales. "
                "The workbook demonstrates this discrepancy, but it does not establish its cause."
            )
        else:
            answer = "The cause cannot be determined from the available Business Knowledge; it does not contain enough row-level evidence to explain the discrepancy."
        return answer

    direct_question = any(term in normalized for term in ("what is", "what's", "total", "how much", "how many", "show", "give", "calculate", "tell me", "provide"))
    if direct_question:
        for concept, terms in (
            ("orders", ("orders", "order count")),
            ("customers", ("customers", "customer count")),
        ):
            if any(term in normalized for term in terms):
                group = metrics.get(concept, {})
                counts = group.get("distinct_counts" if concept == "orders" else "unique_counts", {})
                selected = group.get("selected_column")
                value = counts.get(selected) if selected else None
                if value is not None:
                    return f"Distinct {concept}: {value:,} (source: {selected})."
                return f"{concept.title()} are unavailable in the current Business Knowledge."

        if "margin" in normalized:
            margin = metrics.get("margin", {})
            value = margin.get("margin_percentage") if margin.get("available") else None
            if value is None:
                return "Margin is unavailable in the current Business Knowledge."
            return f"Derived Margin: {_format_number(value)}% (Profit divided by Revenue). This is a mathematical calculation; the units are unverified.{unreliable_note}"

        concept = "profitability" if "profit" in normalized else "sales" if any(term in normalized for term in ("revenue", "sales", "turnover")) else None
        if concept:
            group = metrics.get(concept, {})
            selected = group.get("selected_column")
            value = group.get("metrics_by_column", {}).get(selected, {}).get("total") if selected else None
            formatted = _format_number(value)
            if formatted is None:
                return f"{('Profit' if concept == 'profitability' else 'Revenue')} is unavailable in the current Business Knowledge."
            label = "Profit" if concept == "profitability" else "Revenue"
            response = f"{label} total: {formatted} (source: {selected}; unit unverified)."
            return response + (unreliable_note if concept == "profitability" else "")

    if any(term in normalized for term in ("category", "categories", "product")) and any(term in normalized for term in ("profit", "sales", "revenue")) and any(term in normalized for term in ("lowest", "highest", "top", "best", "worst", "most", "least")):
        insight = next((
            item for item in business_knowledge.get("insights", [])
            if "product_category" in str(item.get("analysis_id", ""))
            and any(term in str(item.get("finding", "")).lower() for term in ("lowest", "highest"))
            and ("profit" in normalized and "profit" in str(item.get("title", "") + item.get("finding", "")).lower()
                 or any(term in normalized for term in ("sales", "revenue")) and "sales" in str(item.get("title", "") + item.get("finding", "")).lower())
        ), None)
        if insight:
            return insight.get("finding", "") + unreliable_note
        return "Product/category performance for that measure is unavailable in the current Business Knowledge."

    return None


def get_selected_provider():
    return create_provider()


def is_supported_business_knowledge(business_knowledge):
    dataset_type = (
        business_knowledge
        .get("summary", {})
        .get("dataset_type")
    )

    return is_supported_domain(dataset_type)


def get_suggested_questions(business_knowledge):
    if not is_supported_business_knowledge(business_knowledge):
        return []

    suggestions = []
    insight_text = " ".join(
        " ".join(
            str(insight.get(key, ""))
            for key in ["title", "finding", "impact_category", "recommendation"]
        ).lower()
        for insight in business_knowledge.get("insights", [])
    )
    health = business_knowledge.get("health", {})

    if "profit" in insight_text or "profitability" in health:
        suggestions.append("Why is profitability low?")

    if "customer" in insight_text or "customers" in health:
        suggestions.append("Which customer segment should I prioritise?")

    if any(keyword in insight_text for keyword in ["region", "market", "geography"]):
        suggestions.append("Which region deserves more investment?")

    recommendation_count = len(business_knowledge.get("recommendations", []))
    for recommendation_number in range(1, min(recommendation_count, 2) + 1):
        suggestions.append(
            f"Explain recommendation {recommendation_number}."
        )

    if business_knowledge.get("priorities"):
        suggestions.append("What should management focus on first?")

    return suggestions[:5]


def answer_question(
    question,
    profile,
    df=None,
    conversation_manager=None,
    provider=None,
    chart_context=None
):
    business_knowledge = profile.get("business_knowledge", {})

    if not is_supported_business_knowledge(business_knowledge):
        return (
            "Conversational business guidance is currently available only for "
            "Retail & Sales datasets. InsightFlow will not fabricate advice "
            "for unsupported domains."
        )

    conversation_manager = conversation_manager or ConversationManager()
    plan_name = get_current_plan()
    if (
        is_pro_only_request(question)
        and not has_plan_feature("advanced_retail_intelligence_full", plan_name)
    ):
        answer = "That information is not available on the current plan. Business Knowledge does not include Pro-only Advanced Retail Intelligence here."
        conversation_manager.add_interaction(question, answer)
        return answer

    missing_metric = requested_missing_metric(question, business_knowledge)
    if missing_metric:
        answer = f"{missing_metric.title()} is unavailable in the current Business Knowledge, so I cannot provide a value or conclusion for it."
        conversation_manager.add_interaction(question, answer)
        return answer

    direct_answer = _direct_business_answer(question, business_knowledge, conversation_manager)
    if direct_answer:
        conversation_manager.add_interaction(question, direct_answer)
        return direct_answer

    provider = provider or get_selected_provider()
    ai_context = build_ai_context(
        business_knowledge,
        chart_context=chart_context,
        plan_name=plan_name
    )
    messages = build_messages(
        ai_context,
        conversation_manager.get_prompt_history(),
        question
    )
    try:
        answer = provider.generate_response(messages)
    except Exception:
        return (
            "The AI provider could not complete this request. Your deterministic "
            "business analysis is still available; check provider configuration and try again."
        )

    if not isinstance(answer, str) or not answer.strip():
        return (
            "The AI provider returned no answer. Your deterministic business "
            "analysis is still available; please try again."
        )

    conversation_manager.add_interaction(question, answer)

    return answer
