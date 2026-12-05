import html
import hashlib
import os

import streamlit as st
import pandas as pd
from src.analysis import (
    get_data_types,
    get_statistics
)
from src.business_catalog import is_monetary_profit_column
from src.business_knowledge import qualify_advanced_profitability
from src.charts import (
    aggregate_metric_by_category,
    aggregate_metric_by_date,
    create_line_chart,
    create_bar_chart,
    create_scatter_chart,
    create_histogram
)
from src.analysis_catalog import get_analysis_catalog
from src.ai.conversation_manager import ConversationManager
from src.profiler import build_profile
from src.qa import answer_question, get_suggested_questions
from src.data_loader import DataLoadingError, load_data
from src.domain_registry import get_domain_display_name, is_supported_domain
from src.product_plan import (
    FREE_PLAN,
    PRO_PLAN,
    can_consume_usage,
    get_current_plan,
    get_plan_display_name,
    has_plan_feature
)
from src.executive_action_planner import get_visible_executive_action_plan


st.set_page_config(
    page_title="InsightFlow | Business Intelligence",
    page_icon=":bar_chart:"
)
st.session_state.setdefault("ai_questions_used", 0)


def render_app_styles():
    st.markdown(
        """
        <style>
        :root {
            --if-bg: #0d1117;
            --if-panel: #151b24;
            --if-panel-muted: #111821;
            --if-border: rgba(148, 163, 184, 0.2);
            --if-text: #f4f7fb;
            --if-muted: #9aa8ba;
            --if-blue: #5b9cff;
            --if-purple: #9b7cff;
        }

        .stApp {
            background: var(--if-bg);
        }

        .block-container {
            max-width: 1180px;
            padding-top: 2.25rem;
            padding-bottom: 4rem;
        }

        [data-testid="stHeader"] {
            background: transparent;
        }

        [data-testid="stFileUploader"] {
            background: var(--if-panel);
            border: 1px solid var(--if-border);
            border-radius: 8px;
            padding: 0.65rem;
        }

        [data-testid="stFileUploader"] section {
            border: 1px dashed rgba(91, 156, 255, 0.58);
            border-radius: 6px;
            background: var(--if-panel-muted);
        }

        div[data-testid="stMetric"] {
            background: var(--if-panel);
            border: 1px solid var(--if-border);
            border-radius: 8px;
            padding: 0.85rem 1rem;
        }

        .if-hero {
            border-bottom: 1px solid var(--if-border);
            padding: 1.1rem 0 1.65rem;
            margin-bottom: 1.35rem;
        }

        .if-eyebrow {
            color: var(--if-blue);
            font-size: 0.76rem;
            font-weight: 700;
            letter-spacing: 0.11em;
            text-transform: uppercase;
            margin-bottom: 0.65rem;
        }

        .if-hero h1 {
            color: var(--if-text);
            font-size: clamp(2.15rem, 5vw, 3.6rem);
            line-height: 1.05;
            margin: 0;
        }

        .if-hero p {
            color: var(--if-muted);
            font-size: 1.08rem;
            margin: 0.8rem 0 0;
            max-width: 600px;
        }

        .if-upload-label {
            color: var(--if-text);
            font-size: 1rem;
            font-weight: 650;
            margin: 0 0 0.35rem;
        }

        .if-upload-note {
            color: var(--if-muted);
            font-size: 0.88rem;
            margin: 0.7rem 0 0;
        }

        .if-scope {
            border-left: 3px solid var(--if-purple);
            color: var(--if-muted);
            font-size: 0.9rem;
            margin-top: 1.15rem;
            padding: 0.1rem 0 0.1rem 0.8rem;
        }

        .if-scope strong {
            color: var(--if-text);
            font-weight: 650;
        }

        .if-dataset-header {
            align-items: baseline;
            border-bottom: 1px solid var(--if-border);
            display: flex;
            gap: 0.7rem;
            justify-content: space-between;
            margin: 0.25rem 0 1.4rem;
            padding-bottom: 0.9rem;
        }

        .if-dataset-name {
            color: var(--if-text);
            font-size: 1.15rem;
            font-weight: 700;
        }

        .if-dataset-meta {
            color: var(--if-muted);
            font-size: 0.84rem;
        }

        @media (max-width: 640px) {
            .block-container {
                padding-top: 1.25rem;
            }

            .if-dataset-header {
                align-items: flex-start;
                flex-direction: column;
                gap: 0.2rem;
            }
        }
        </style>
        """,
        unsafe_allow_html=True
    )


def render_landing_header(container=None):
    target = container or st
    target.markdown(
        """
        <section class="if-hero">
            <div class="if-eyebrow">Business intelligence for better decisions</div>
            <h1>From Data to Decisions</h1>
            <p>Turn your business data into a clear view of what is happening and what deserves attention.</p>
        </section>
        """,
        unsafe_allow_html=True
    )


def render_dataset_header(uploaded_file):
    header_column, action_column = st.columns([5, 1])

    with header_column:
        st.markdown(
            (
                '<div class="if-dataset-header">'
                f'<span class="if-dataset-name">{html.escape(uploaded_file.name)}</span>'
                f'<span class="if-dataset-meta">{get_plan_display_name()} plan - ready for analysis</span>'
                '</div>'
            ),
            unsafe_allow_html=True
        )

    with action_column:
        if st.button("Change dataset", key="change_dataset"):
            clear_dataset_session_state()
            st.session_state.dataset_upload_version = (
                st.session_state.get("dataset_upload_version", 0) + 1
            )
            st.rerun()


def get_dataset_identity(uploaded_file):
    """Identify the uploaded dataset by metadata and its complete contents."""
    content = uploaded_file.getvalue()
    filename = str(getattr(uploaded_file, "name", ""))
    file_type = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    digest = hashlib.sha256(content).hexdigest()
    return f"{filename}|{file_type}|{digest}", content


def get_chart_key(chart_type, identity, area, chart_name):
    """Return a stable Plotly identity for standard and custom charts."""
    digest = hashlib.sha256(str(identity).encode("utf-8")).hexdigest()[:12]
    return f"{chart_type}_{area}_{chart_name}_{digest}"


BUSINESS_AREA_CONFIG = {
    "Sales": {
        "description": "Understand how your revenue and sales performance are evolving."
    },
    "Profitability": {
        "description": "Understand where your business is creating or losing margin."
    },
    "Customers": {
        "description": "Understand your customer base and concentration."
    },
    "Products": {
        "description": "Understand which products drive your business."
    }
}


def clear_dataset_session_state():
    """Clear dataset-bound results while retaining session preferences and limits."""
    dataset_state_keys = {
        "active_dataset",
        "ai_dataset_key",
        "ai_conversation_manager",
        "ai_question",
        "sales_ai_dataset_key",
        "sales_ai_conversation_manager",
        "sales_ai_question",
        "profitability_ai_dataset_key",
        "profitability_ai_conversation_manager",
        "profitability_ai_question",
        "customers_ai_dataset_key",
        "customers_ai_conversation_manager",
        "customers_ai_question",
        "products_ai_dataset_key",
        "products_ai_conversation_manager",
        "products_ai_question",
    }
    custom_analysis_prefixes = (
        "sales_custom_",
        "profitability_custom_",
        "customers_custom_",
        "products_custom_",
    )
    for state_key in list(st.session_state.keys()):
        if state_key in dataset_state_keys or state_key.startswith(custom_analysis_prefixes):
            del st.session_state[state_key]


def render_main_navigation():
    return st.radio(
        "Business area",
        ["Overview", *BUSINESS_AREA_CONFIG],
        horizontal=True,
        key="main_navigation",
        label_visibility="collapsed"
    )


def render_kpi_card(
    label,
    value=None,
    comparison=None,
    status=None,
    supporting_text=None
):
    display_value = "Not available" if value is None else value
    metric_help = supporting_text or status
    st.metric(label, display_value, delta=comparison, help=metric_help)


def render_analysis_grid(analysis_cards=None):
    analysis_cards = list(analysis_cards or [])[:4]

    if not analysis_cards:
        st.caption("Area-specific analyses will appear when they are available.")
        return

    columns = st.columns(2)
    for index, analysis in enumerate(analysis_cards):
        with columns[index % 2]:
            render_card(
                analysis.get("title", "Business analysis"),
                html.escape(analysis.get("description", "Analysis available.")),
                accent="#5b9cff"
            )


def render_analysis_coverage(area, has_analysis=False, missing_concepts=None):
    if has_analysis:
        return

    missing_text = ""
    if missing_concepts:
        missing_text = " Missing concepts: " + ", ".join(missing_concepts) + "."

    st.info(
        f"Based on the information available in your dataset, InsightFlow "
        f"could only provide a limited analysis of {area.lower()}."
        f"{missing_text}"
    )


def get_visible_advanced_retail_insights(profile, plan_name=None):
    if not has_plan_feature("advanced_retail_intelligence_full", plan_name):
        return []

    return profile.get("advanced_retail_insights", [])


def render_custom_analysis_entry(key):
    with st.expander("Create Custom Analysis", expanded=False):
        st.caption("Build a supported business view from the available dataset concepts.")
        st.selectbox("Metric", ["Available in a future analysis step"], key=f"{key}_metric", disabled=True)
        st.selectbox("Dimension", ["Available in a future analysis step"], key=f"{key}_dimension", disabled=True)
        st.button("Create analysis", key=f"{key}_submit", disabled=True)


def render_ask_insightflow_entry(key):
    with st.expander("Ask InsightFlow", expanded=False):
        st.caption("Ask a business question from the Overview AI Assistant.")
        st.text_input(
            "What would you like to know?",
            placeholder="Ask about your business...",
            key=f"{key}_question",
            disabled=True
        )


def render_key_business_insight(insight=None):
    st.markdown("**Key business insight**")

    if not insight:
        st.caption("No area-specific insight is available yet.")
        return

    insight_text = insight.get("finding") or insight.get("title", "Business insight")
    body = html.escape(str(insight_text))
    recommendation = insight.get("recommendation")
    if recommendation:
        body += f"<br><strong>Recommended action:</strong> {html.escape(str(recommendation))}"

    render_card(
        insight.get("title", "Business insight"),
        body,
        accent="#5b9cff"
    )


def render_business_area_page(area, profile, business_insights=None):
    config = BUSINESS_AREA_CONFIG[area]
    st.header(area)
    st.caption(config["description"])

    kpi_columns = st.columns(3)
    for index, label in enumerate(("Primary KPI", "Secondary KPI", "Supporting KPI")):
        with kpi_columns[index]:
            render_kpi_card(
                label,
                supporting_text="Area-specific KPI selection will be added in the next unit."
            )

    st.subheader("Analyses")
    render_analysis_grid()
    render_analysis_coverage(area)

    action_columns = st.columns(2)
    with action_columns[0]:
        render_custom_analysis_entry(f"{area.lower()}_custom")
    with action_columns[1]:
        render_ask_insightflow_entry(f"{area.lower()}_ask")

    render_key_business_insight()


SALES_ANALYSIS_PRIORITY = [
    "sales_over_time",
    "sales_by_product_category",
    "sales_by_geography",
    "sales_by_customer_segment"
]


def get_first_column_metric(metric_group, value_key):
    selected_column = metric_group.get("selected_column")
    metrics_by_column = metric_group.get("metrics_by_column", {})
    if "selected_column" in metric_group:
        if selected_column not in metrics_by_column:
            return selected_column, None
        value = metrics_by_column[selected_column].get(value_key)
        return selected_column, value if is_usable_metric_value(value) else None
    for column, values in metric_group.get("metrics_by_column", {}).items():
        if is_usable_metric_value(values.get(value_key)):
            return column, values[value_key]
    return None, None


def is_usable_metric_value(value):
    if value is None or isinstance(value, bool):
        return False
    try:
        return bool(pd.notna(value) and abs(float(value)) != float("inf"))
    except (TypeError, ValueError, OverflowError):
        return False


def get_first_profit_metric(metric_group):
    selected = metric_group.get("selected_column")
    metrics = metric_group.get("metrics_by_column", {})
    if "selected_column" in metric_group:
        if selected not in metrics or not is_monetary_profit_column(selected):
            return selected, None
        value = metrics[selected].get("total")
        return selected, value if is_usable_metric_value(value) else None
    for column, values in metrics.items():
        if is_usable_metric_value(values.get("total")) and is_monetary_profit_column(column):
            return column, values["total"]
    return None, None


def is_profitability_unreliable(profile):
    health = profile.get("business_health", {}).get("profitability", {})
    return health.get("reliability") in {"unreliable", "insufficiently_validated"}


def get_profitability_reliability_warning(profile):
    health = profile.get("business_health", {}).get("profitability", {})
    if not is_profitability_unreliable(profile):
        return None
    check = health.get("reliability_check", {})
    if health.get("reliability") == "unreliable":
        reason = (
            f"{check.get('anomaly_row_count', 0):,} of "
            f"{check.get('checked_row_count', 0):,} eligible rows have absolute Profit above Sales, "
            "implying an absolute margin above 100%."
        )
    else:
        reason = "There are not enough matched rows with positive Sales to validate Profit against Sales."
    return (
        "Profitability interpretation is unreliable. " + reason
        + " Validate the data before interpreting profit-based results or rankings."
    )


def is_profitability_analysis(analysis):
    analysis_id = str(analysis.get("id") or analysis.get("analysis_id") or "")
    metrics = analysis.get("matched_concepts", {}).get("metrics", {})
    return (
        "profitability" in analysis_id
        or "profitability" in metrics
        or analysis_id == "discount_vs_profitability"
        or "profit" in str(analysis.get("metric", "")).lower()
        or "profit" in str(analysis.get("title", "")).lower()
    )


def mark_profitability_kpi_unreliable(profile, supporting_text):
    if not is_profitability_unreliable(profile):
        return supporting_text
    return f"Unreliable calculation - {supporting_text}"


def get_profitability_chart_warning(profile, analysis):
    if is_profitability_unreliable(profile) and is_profitability_analysis(analysis):
        return "This Profit-based result is unreliable; do not interpret its category or customer ranking as validated."
    return None


def get_metric_source_label(profile, concept, column):
    if column is None:
        return "Not available"
    selection = (
        profile.get("business_metrics", {})
        .get("semantic_selection", {})
        .get("metrics", {})
        .get(concept, {})
    )
    if selection.get("column") == column and selection.get("status") == "provisional":
        return f"{column} — confirm it represents {concept}"
    if selection.get("column") == column and selection.get("status") == "ambiguous":
        return f"{column} selected from multiple matching fields"
    return str(column)


def format_margin_percentage(value):
    if value is None:
        return "Not available"
    return f"{value:.2f}%"


def get_sales_kpis(profile):
    business_metrics = profile.get("business_metrics", {})
    kpis = []
    sales_metrics = business_metrics.get("sales", {})

    revenue_column, revenue_total = get_first_column_metric(sales_metrics, "total")
    _, sales_count = get_first_column_metric(sales_metrics, "count")

    if revenue_total is not None:
        kpis.append({
            "label": "Revenue",
            "value": format_overview_value(revenue_total, compact=True),
            "supporting_text": get_metric_source_label(profile, "sales", revenue_column)
        })

    order_column = None
    order_count = None
    order_metrics = business_metrics.get("orders", {})
    order_counts = order_metrics.get("distinct_counts", {})
    selected_order = order_metrics.get("selected_column")
    if "selected_column" in order_metrics:
        if selected_order in order_counts:
            order_column, order_count = selected_order, order_counts[selected_order]
    elif order_counts:
        order_column, order_count = next(iter(order_counts.items()))

    if order_count is not None:
        kpis.append({
            "label": "Orders",
            "value": format_overview_value(order_count),
            "supporting_text": str(order_column)
        })
    elif sales_count is not None:
        kpis.append({
            "label": "Sales records",
            "value": format_overview_value(sales_count),
            "supporting_text": str(revenue_column or "Sales records")
        })

    if revenue_total is not None:
        denominator = order_count if order_count is not None else sales_count
        if denominator:
            average_revenue = revenue_total / denominator
            if order_count is not None:
                kpis.append({
                    "label": "Average Order Value",
                    "value": format_overview_value(average_revenue, compact=True),
                    "supporting_text": "Revenue / valid order count"
                })
            elif sales_count is not None:
                kpis.append({
                    "label": "Average Revenue per Record",
                    "value": format_overview_value(average_revenue, compact=True),
                    "supporting_text": "Revenue / sales records"
                })

    if len(kpis) < 3:
        kpis.append({
            "label": "Records",
            "value": format_overview_value(profile.get("rows", 0), compact=True),
            "supporting_text": "Dataset"
        })

    return kpis[:3]


def get_sales_analyses(available_analyses, analysis_catalog):
    catalog_by_id = get_analysis_by_id(analysis_catalog)
    available_by_id = get_available_analysis_by_id(available_analyses)
    selected = []

    for analysis_id in SALES_ANALYSIS_PRIORITY:
        resolved = available_by_id.get(analysis_id)
        if resolved and resolved.get("available"):
            selected.append({
                **catalog_by_id.get(analysis_id, {}),
                **resolved
            })

    return selected[:4]


def render_sales_analysis_card(df, analysis):
    matched_concepts = analysis.get("matched_concepts", {})
    metrics = matched_concepts.get("metrics", {})
    dimensions = matched_concepts.get("dimensions", {})
    metric_column = next(iter(metrics.values()), [None])[0]
    dimension_column = next(iter(dimensions.values()), [None])[0]

    if not metric_column:
        return False

    with st.container(border=True):
        st.markdown(f"**{html.escape(analysis.get('title', 'Sales analysis'))}**")
        st.caption(analysis.get("business_question", "Deterministic sales analysis."))

        if analysis.get("preferred_chart") == "line" and dimension_column:
            chart_df = aggregate_metric_by_date(df, dimension_column, metric_column)
            if chart_df.empty:
                st.caption("No valid time values are available for this analysis.")
                return False
            figure = create_line_chart(chart_df, dimension_column, metric_column)
        elif analysis.get("preferred_chart") == "bar" and dimension_column:
            chart_df = aggregate_metric_by_category(df, dimension_column, metric_column)
            if chart_df.empty:
                st.caption("No complete category values are available for this analysis.")
                return False
            figure = create_bar_chart(chart_df, dimension_column, metric_column)
        else:
            return False

        st.plotly_chart(figure, width="stretch", key=get_chart_key("plotly", st.session_state.get("active_dataset", {}).get("identity", ""), "sales", analysis.get("id", "chart")))

    return True


def render_sales_custom_analysis(df, profile, key_prefix="sales", area_label="sales"):
    metric_options = list(profile.get("meaningful_numeric_columns", []))
    dimension_options = []
    if profile.get("date_column"):
        dimension_options.append(profile["date_column"])
    dimension_options.extend(profile.get("meaningful_categorical_columns", []))

    with st.expander("Create Custom Analysis", expanded=False):
        if not metric_options:
            st.info(f"A custom {area_label} analysis needs at least one valid numeric metric.")
            return

        metric = st.selectbox("Metric", metric_options, key=f"{key_prefix}_custom_metric")
        dimension = st.selectbox(
            "Dimension",
            ["No dimension", *dimension_options],
            key=f"{key_prefix}_custom_dimension"
        )
        aggregation = st.selectbox(
            "Aggregation",
            ["Sum"],
            key=f"{key_prefix}_custom_aggregation"
        )
        chart_options = (
            ["Line"]
            if dimension == profile.get("date_column")
            else (["Bar"] if dimension != "No dimension" else ["Histogram"])
        )
        chart_type = st.selectbox(
            "Chart type",
            chart_options,
            key=f"{key_prefix}_custom_chart_type"
        )

        if not st.button(
            "Create analysis",
            key=f"{key_prefix}_custom_submit",
            type="primary"
        ):
            return

        if chart_type == "Line":
            result = aggregate_metric_by_date(df, dimension, metric)
            figure = create_line_chart(result, dimension, metric)
        elif chart_type == "Bar":
            result = aggregate_metric_by_category(df, dimension, metric)
            figure = create_bar_chart(result, dimension, metric)
        else:
            figure = create_histogram(df, metric)

        with st.container(border=True):
            st.markdown(f"**Custom {area_label} analysis**")
            st.caption(f"{metric} - {aggregation} - {chart_type}")
            if is_profitability_unreliable(profile) and is_monetary_profit_column(metric):
                st.caption("This chart uses unreliable Profit values; treat the result as a calculation, not a validated business conclusion.")
            st.plotly_chart(figure, width="stretch", key=get_chart_key("plotly", st.session_state.get("active_dataset", {}).get("identity", ""), f"custom_{key_prefix}", f"{chart_type.lower()}_{metric}_{dimension}"))


def get_sales_insight(business_insights):
    for insight in business_insights:
        if insight.get("business_area") == "Sales" or insight.get("analysis_id") == "sales_by_geography":
            return insight
    return None


def render_sales_ai_entry(profile, dataset_name):
    with st.expander("Ask InsightFlow", expanded=False):
        st.caption("Ask a sales question grounded in the available Business Knowledge.")
        with st.form("sales_ai_question_form"):
            question = st.text_input(
                "What would you like to know?",
                placeholder="Which products generate the most sales?",
                key="sales_ai_question"
            )
            submitted = st.form_submit_button("Ask InsightFlow", type="primary")

        dataset_key = f"{dataset_name}:sales"
        if st.session_state.get("sales_ai_dataset_key") != dataset_key:
            st.session_state.sales_ai_dataset_key = dataset_key
            st.session_state.sales_ai_conversation_manager = ConversationManager()

        if submitted and question.strip():
            questions_used = st.session_state.get("ai_questions_used", 0)
            if can_consume_usage("ai_questions_per_session", questions_used):
                answer_question(
                    question.strip(),
                    profile,
                    conversation_manager=st.session_state.sales_ai_conversation_manager
                )
                st.session_state.ai_questions_used = questions_used + 1
            else:
                st.info("The Free plan AI question limit has been reached.")

        render_ai_conversation(st.session_state.sales_ai_conversation_manager)


def render_sales_page(df, profile, dataset_name):
    st.header("Sales")
    st.caption("Understand how your revenue and sales performance are evolving.")

    kpis = get_sales_kpis(profile)
    kpi_columns = st.columns(3)
    for column, kpi in zip(kpi_columns, kpis):
        with column:
            render_kpi_card(
                kpi["label"],
                kpi["value"],
                supporting_text=kpi["supporting_text"]
            )

    analysis_catalog = get_analysis_catalog()
    sales_analyses = get_sales_analyses(
        profile.get("available_analyses", []),
        analysis_catalog
    )

    st.subheader("Sales analyses")
    rendered_count = 0
    for index in range(0, len(sales_analyses), 2):
        columns = st.columns(2)
        for column, analysis in zip(columns, sales_analyses[index:index + 2]):
            with column:
                if render_sales_analysis_card(df, analysis):
                    rendered_count += 1

    render_analysis_coverage("sales", has_analysis=rendered_count == 4)
    render_sales_custom_analysis(df, profile)
    render_sales_ai_entry(profile, dataset_name)
    render_key_business_insight(get_sales_insight(profile.get("business_insights", [])))


PROFITABILITY_ANALYSIS_PRIORITY = [
    "profitability_over_time",
    "profitability_by_product_category",
    "discount_vs_profitability",
    "profitability_by_geography",
    "profitability_by_customer_segment"
]


def get_profitability_kpis(profile):
    business_metrics = profile.get("business_metrics", {})
    kpis = []
    profitability_metrics = business_metrics.get("profitability", {})

    profit_column, profit_total = get_first_profit_metric(profitability_metrics)

    if profit_total is not None:
        kpis.append({
            "label": "Profit",
            "value": format_overview_value(profit_total, compact=True),
            "supporting_text": mark_profitability_kpi_unreliable(
                profile, get_metric_source_label(profile, "profitability", profit_column)
            )
        })

    sales_metrics = business_metrics.get("sales", {})
    revenue_column, revenue_total = get_first_column_metric(sales_metrics, "total")
    _, sales_count = get_first_column_metric(sales_metrics, "count")

    if revenue_total is not None:
        kpis.append({
            "label": "Revenue",
            "value": format_overview_value(revenue_total, compact=True),
            "supporting_text": get_metric_source_label(profile, "sales", revenue_column)
        })

    margin = business_metrics.get("margin", {})
    if margin.get("available") and margin.get("margin_percentage") is not None:
        kpis.append({
            "label": "Margin",
            "value": format_margin_percentage(margin["margin_percentage"]),
            "supporting_text": mark_profitability_kpi_unreliable(
                profile, "Derived: Profit / Revenue"
            )
        })

    if len(kpis) < 3 and sales_count is not None:
        kpis.append({
            "label": "Sales records",
            "value": format_overview_value(sales_count),
            "supporting_text": "Sales records"
        })

    if len(kpis) < 3:
        kpis.append({
            "label": "Records",
            "value": format_overview_value(profile.get("rows", 0), compact=True),
            "supporting_text": "Dataset"
        })

    while len(kpis) < 3:
        kpis.append({
            "label": "Profitability metric",
            "value": None,
            "supporting_text": "Not available in this dataset"
        })

    return kpis[:3]


def render_profitability_analysis_card(df, analysis, profile=None):
    matched_concepts = analysis.get("matched_concepts", {})
    metrics = matched_concepts.get("metrics", {})
    dimensions = matched_concepts.get("dimensions", {})
    metric_column = next(iter(metrics.values()), [None])[0]
    dimension_column = next(iter(dimensions.values()), [None])[0]

    if not metric_column:
        return False

    with st.container(border=True):
        st.markdown(f"**{html.escape(analysis.get('title', 'Profitability analysis'))}**")
        st.caption(analysis.get("business_question", "Deterministic profitability analysis."))
        chart_warning = get_profitability_chart_warning(profile or {}, analysis)
        if chart_warning:
            st.caption(chart_warning)

        if analysis.get("preferred_chart") == "line" and dimension_column:
            chart_df = aggregate_metric_by_date(df, dimension_column, metric_column)
            if chart_df.empty:
                st.caption("No valid time values are available for this analysis.")
                return False
            figure = create_line_chart(chart_df, dimension_column, metric_column)
        elif analysis.get("preferred_chart") == "bar" and dimension_column:
            chart_df = aggregate_metric_by_category(df, dimension_column, metric_column)
            if chart_df.empty:
                st.caption("No complete category values are available for this analysis.")
                return False
            figure = create_bar_chart(chart_df, dimension_column, metric_column)
        elif analysis.get("preferred_chart") == "scatter":
            discount_column = metrics.get("discount", [None])[0]
            profitability_column = metrics.get("profitability", [None])[0]
            if not discount_column or not profitability_column:
                return False
            paired = df[[discount_column, profitability_column]].dropna()
            if len(paired) < 4 or paired[discount_column].nunique() < 2:
                st.caption("There is not enough complete discount and profit data for a comparison.")
                return False
            figure = create_scatter_chart(df, discount_column, profitability_column)
            st.caption("This chart shows an observed relationship; it does not establish that discounts caused a profit change.")
        else:
            return False

        st.plotly_chart(figure, width="stretch", key=get_chart_key("plotly", st.session_state.get("active_dataset", {}).get("identity", ""), "profitability", analysis.get("id", "chart")))

    return True


def get_profitability_analyses(available_analyses, analysis_catalog):
    catalog_by_id = get_analysis_by_id(analysis_catalog)
    available_by_id = get_available_analysis_by_id(available_analyses)
    selected = []

    for analysis_id in PROFITABILITY_ANALYSIS_PRIORITY:
        resolved = available_by_id.get(analysis_id)
        if resolved and resolved.get("available"):
            selected.append({
                **catalog_by_id.get(analysis_id, {}),
                **resolved
            })

    return selected[:4]


def render_profitability_custom_analysis(df, profile):
    metric_options = list(profile.get("meaningful_numeric_columns", []))
    dimension_options = []
    if profile.get("date_column"):
        dimension_options.append(profile["date_column"])
    dimension_options.extend(profile.get("meaningful_categorical_columns", []))

    with st.expander("Create Custom Analysis", expanded=False):
        if not metric_options:
            st.info("A custom profitability analysis needs at least one valid numeric metric.")
            return

        metric = st.selectbox("Metric", metric_options, key="profitability_custom_metric")
        dimension = st.selectbox(
            "Dimension",
            ["No dimension", *dimension_options],
            key="profitability_custom_dimension"
        )
        aggregation = st.selectbox(
            "Aggregation",
            ["Sum"],
            key="profitability_custom_aggregation"
        )
        chart_type = st.selectbox(
            "Chart type",
            ["Line"] if dimension == profile.get("date_column")
            else (["Bar"] if dimension != "No dimension" else ["Histogram"]),
            key="profitability_custom_chart_type"
        )

        if not st.button(
            "Create analysis",
            key="profitability_custom_submit",
            type="primary"
        ):
            return

        if chart_type == "Line":
            result = aggregate_metric_by_date(df, dimension, metric)
            figure = create_line_chart(result, dimension, metric)
        elif chart_type == "Bar":
            result = aggregate_metric_by_category(df, dimension, metric)
            figure = create_bar_chart(result, dimension, metric)
        else:
            figure = create_histogram(df, metric)

        with st.container(border=True):
            st.markdown("**Custom profitability analysis**")
            st.caption(f"{metric} - {aggregation} - {chart_type}")
            if is_profitability_unreliable(profile) and is_monetary_profit_column(metric):
                st.caption("This chart uses unreliable Profit values; treat the result as a calculation, not a validated business conclusion.")
            st.plotly_chart(figure, width="stretch", key=get_chart_key("plotly", st.session_state.get("active_dataset", {}).get("identity", ""), "custom_profitability", f"{chart_type.lower()}_{metric}_{dimension}"))


def get_profitability_insight(business_insights):
    for insight in business_insights:
        if insight.get("business_area") == "Profitability" or insight.get("analysis_id") == "discount_vs_profitability":
            return insight
    return None


def render_profitability_ai_entry(profile, dataset_name):
    with st.expander("Ask InsightFlow", expanded=False):
        st.caption("Ask a profitability question grounded in the available Business Knowledge.")
        with st.form("profitability_ai_question_form"):
            question = st.text_input(
                "What would you like to know?",
                placeholder="Which products generate the most profit?",
                key="profitability_ai_question"
            )
            submitted = st.form_submit_button("Ask InsightFlow", type="primary")

        dataset_key = f"{dataset_name}:profitability"
        if st.session_state.get("profitability_ai_dataset_key") != dataset_key:
            st.session_state.profitability_ai_dataset_key = dataset_key
            st.session_state.profitability_ai_conversation_manager = ConversationManager()

        if submitted and question.strip():
            questions_used = st.session_state.get("ai_questions_used", 0)
            if can_consume_usage("ai_questions_per_session", questions_used):
                answer_question(
                    question.strip(),
                    profile,
                    conversation_manager=st.session_state.profitability_ai_conversation_manager
                )
                st.session_state.ai_questions_used = questions_used + 1
            else:
                st.info("The Free plan AI question limit has been reached.")

        render_ai_conversation(
            st.session_state.profitability_ai_conversation_manager
        )


def render_profitability_page(df, profile, dataset_name):
    st.header("Profitability")
    st.caption("Understand where your business is creating or losing margin.")

    reliability_warning = get_profitability_reliability_warning(profile)
    if reliability_warning:
        st.warning(reliability_warning)

    kpis = get_profitability_kpis(profile)
    kpi_columns = st.columns(3)
    for column, kpi in zip(kpi_columns, kpis):
        with column:
            render_kpi_card(
                kpi["label"],
                kpi["value"],
                supporting_text=kpi["supporting_text"]
            )

    analyses = get_profitability_analyses(
        profile.get("available_analyses", []),
        get_analysis_catalog()
    )

    st.subheader("Profitability analyses")
    rendered_count = 0
    for index in range(0, len(analyses), 2):
        columns = st.columns(2)
        for column, analysis in zip(columns, analyses[index:index + 2]):
            with column:
                if render_profitability_analysis_card(df, analysis, profile):
                    rendered_count += 1

    render_analysis_coverage("profitability", has_analysis=rendered_count == 4)
    render_profitability_custom_analysis(df, profile)
    render_profitability_ai_entry(profile, dataset_name)
    render_key_business_insight(
        get_profitability_insight(profile.get("business_insights", []))
    )


CUSTOMER_ANALYSIS_PRIORITY = [
    "sales_by_customer_segment",
    "profitability_by_customer_segment"
]


def get_customer_kpis(profile):
    business_metrics = profile.get("business_metrics", {})
    kpis = []
    customer_metrics = business_metrics.get("customers", {})

    customer_column = None
    customer_count = None
    customer_counts = customer_metrics.get("unique_counts", {})
    selected_customer = customer_metrics.get("selected_column")
    if "selected_column" in customer_metrics:
        if selected_customer in customer_counts:
            customer_column, customer_count = selected_customer, customer_counts[selected_customer]
    elif customer_counts:
        customer_column, customer_count = next(iter(customer_counts.items()))

    if customer_count is not None:
        kpis.append({
            "label": "Total Customers",
            "value": format_overview_value(customer_count),
            "supporting_text": str(customer_column)
        })

    sales_metrics = business_metrics.get("sales", {})
    revenue_column, revenue_total = get_first_column_metric(sales_metrics, "total")
    _, sales_count = get_first_column_metric(sales_metrics, "count")

    if revenue_total is not None:
        kpis.append({
            "label": "Revenue",
            "value": format_overview_value(revenue_total, compact=True),
            "supporting_text": get_metric_source_label(profile, "sales", revenue_column)
        })

    if (
        revenue_total is not None
        and customer_count is not None
        and customer_count > 0
    ):
        kpis.append({
            "label": "Revenue per Customer",
            "value": format_overview_value(revenue_total / customer_count, compact=True),
            "supporting_text": "Revenue / valid unique customer count"
        })

    if len(kpis) < 3 and sales_count is not None:
        kpis.append({
            "label": "Sales records",
            "value": format_overview_value(sales_count),
            "supporting_text": "Sales records"
        })

    if len(kpis) < 3:
        kpis.append({
            "label": "Records",
            "value": format_overview_value(profile.get("rows", 0), compact=True),
            "supporting_text": "Dataset"
        })

    while len(kpis) < 3:
        kpis.append({
            "label": "Customer metric",
            "value": None,
            "supporting_text": "Not available in this dataset"
        })

    return kpis[:3]


def get_customer_analyses(available_analyses, analysis_catalog):
    catalog_by_id = get_analysis_by_id(analysis_catalog)
    available_by_id = get_available_analysis_by_id(available_analyses)
    selected = []

    for analysis_id in CUSTOMER_ANALYSIS_PRIORITY:
        resolved = available_by_id.get(analysis_id)
        if resolved and resolved.get("available"):
            selected.append({
                **catalog_by_id.get(analysis_id, {}),
                **resolved
            })

    return selected[:4]


def render_customer_advanced_card(analysis):
    findings = analysis.get("findings", [])
    if not findings:
        return False

    body = "<ul style='margin:0;padding-left:1.2rem;'>"
    body += "".join(
        f"<li>{html.escape(str(finding))}</li>"
        for finding in findings[:2]
    )
    body += "</ul>"
    render_card(
        analysis.get("title", "Customer intelligence"),
        body,
        accent="#9b7cff"
    )
    return True


def get_customer_advanced_analyses(profile, plan_name=None):
    return [
        analysis
        for analysis in get_visible_advanced_retail_insights(profile, plan_name)
        if analysis.get("analysis_id") in {
            "customer_concentration",
            "customer_dependency"
        }
    ]


def render_customers_ai_entry(profile, dataset_name):
    with st.expander("Ask InsightFlow", expanded=False):
        st.caption("Ask a customer question grounded in the available Business Knowledge.")
        with st.form("customers_ai_question_form"):
            question = st.text_input(
                "What would you like to know?",
                placeholder="Which customer segment generates the most revenue?",
                key="customers_ai_question"
            )
            submitted = st.form_submit_button("Ask InsightFlow", type="primary")

        dataset_key = f"{dataset_name}:customers"
        if st.session_state.get("customers_ai_dataset_key") != dataset_key:
            st.session_state.customers_ai_dataset_key = dataset_key
            st.session_state.customers_ai_conversation_manager = ConversationManager()

        if submitted and question.strip():
            questions_used = st.session_state.get("ai_questions_used", 0)
            if can_consume_usage("ai_questions_per_session", questions_used):
                answer_question(
                    question.strip(),
                    profile,
                    conversation_manager=st.session_state.customers_ai_conversation_manager
                )
                st.session_state.ai_questions_used = questions_used + 1
            else:
                st.info("The Free plan AI question limit has been reached.")

        render_ai_conversation(
            st.session_state.customers_ai_conversation_manager
        )


def get_customers_insight(business_insights):
    for insight in business_insights:
        if insight.get("business_area") == "Customers" or insight.get("analysis_id") == "sales_by_customer_segment":
            return insight
    return None


def render_customers_page(df, profile, dataset_name):
    st.header("Customers")
    st.caption("Understand your customer base, value and concentration.")

    if is_profitability_unreliable(profile):
        st.warning(get_profitability_reliability_warning(profile))

    kpis = get_customer_kpis(profile)
    kpi_columns = st.columns(3)
    for column, kpi in zip(kpi_columns, kpis):
        with column:
            render_kpi_card(
                kpi["label"],
                kpi["value"],
                supporting_text=kpi["supporting_text"]
            )

    analyses = get_customer_analyses(
        profile.get("available_analyses", []),
        get_analysis_catalog()
    )
    st.subheader("Customer analyses")
    rendered_count = 0
    for index in range(0, len(analyses), 2):
        columns = st.columns(2)
        for column, analysis in zip(columns, analyses[index:index + 2]):
            with column:
                if render_profitability_analysis_card(df, analysis, profile):
                    rendered_count += 1

    for analysis in get_customer_advanced_analyses(profile):
        if render_customer_advanced_card(analysis):
            rendered_count += 1

    render_analysis_coverage("customers", has_analysis=rendered_count == 4)
    render_sales_custom_analysis(
        df,
        profile,
        key_prefix="customers",
        area_label="customer"
    )
    render_customers_ai_entry(profile, dataset_name)
    render_key_business_insight(
        get_customers_insight(profile.get("business_insights", []))
    )


PRODUCT_ANALYSIS_PRIORITY = [
    "sales_by_product_category",
    "profitability_by_product_category",
    "quantity_by_product_category"
]


def get_product_analyses(available_analyses, analysis_catalog):
    catalog_by_id = get_analysis_by_id(analysis_catalog)
    available_by_id = get_available_analysis_by_id(available_analyses)
    selected = []

    for analysis_id in PRODUCT_ANALYSIS_PRIORITY:
        resolved = available_by_id.get(analysis_id)
        if resolved and resolved.get("available"):
            selected.append({
                **catalog_by_id.get(analysis_id, {}),
                **resolved
            })

    return selected[:4]


def get_product_advanced_analyses(profile, plan_name=None):
    preferred_titles = (
        "Product Dependency",
        "ABC Classification",
        "Profit Concentration",
        "Revenue Concentration",
        "Pareto Analysis"
    )
    available = [
        analysis
        for analysis in get_visible_advanced_retail_insights(profile, plan_name)
        if any(
            str(analysis.get("title", "")).startswith(prefix)
            for prefix in preferred_titles
        )
    ]
    selected = []

    for prefix in preferred_titles:
        analysis = next(
            (
                item
                for item in available
                if str(item.get("title", "")).startswith(prefix)
            ),
            None
        )
        if not analysis:
            continue

        if prefix == "Pareto Analysis" and any(
            str(item.get("title", "")).startswith("Revenue Concentration")
            for item in selected
        ):
            continue

        selected.append(analysis)

    return selected


def get_product_page_analyses(profile, analysis_catalog, plan_name=None):
    catalog_analyses = get_product_analyses(
        profile.get("available_analyses", []),
        analysis_catalog
    )
    advanced_analyses = get_product_advanced_analyses(profile, plan_name)
    selected_catalog = [
        analysis
        for analysis in catalog_analyses
        if analysis.get("id") in {
            "sales_by_product_category",
            "profitability_by_product_category"
        }
    ]
    fallback_catalog = [
        analysis
        for analysis in catalog_analyses
        if analysis.get("id") not in {
            "sales_by_product_category",
            "profitability_by_product_category"
        }
    ]
    selected_advanced = advanced_analyses[:max(0, 4 - len(selected_catalog))]

    if len(selected_catalog) + len(selected_advanced) < 4:
        selected_catalog.extend(
            fallback_catalog[:4 - len(selected_catalog) - len(selected_advanced)]
        )

    return selected_catalog, selected_advanced


def get_product_kpis(profile):
    business_metrics = profile.get("business_metrics", {})
    kpis = []
    product_analysis = next(
        (
            analysis
            for analysis in profile.get("available_analyses", [])
            if analysis.get("id") == "sales_by_product_category"
            and analysis.get("available")
        ),
        None
    )
    product_column = (
        product_analysis.get("matched_concepts", {})
        .get("dimensions", {})
        .get("product_category", [None])[0]
        if product_analysis
        else None
    )

    if product_column:
        kpis.append({
            "label": "Product categories",
            "value": format_overview_value(
                profile.get("cardinality", {}).get(product_column)
            ),
            "supporting_text": str(product_column)
        })

    sales_metrics = business_metrics.get("sales", {})
    revenue_column, revenue_total = get_first_column_metric(sales_metrics, "total")

    if revenue_total is not None:
        kpis.append({
            "label": "Revenue",
            "value": format_overview_value(revenue_total, compact=True),
            "supporting_text": get_metric_source_label(profile, "sales", revenue_column)
        })

    profitability_metrics = business_metrics.get("profitability", {})
    profit_column, profit_total = get_first_profit_metric(profitability_metrics)

    if profit_total is not None:
        kpis.append({
            "label": "Profit",
            "value": format_overview_value(profit_total, compact=True),
            "supporting_text": mark_profitability_kpi_unreliable(
                profile, get_metric_source_label(profile, "profitability", profit_column)
            )
        })

    if len(kpis) < 3:
        kpis.append({
            "label": "Records",
            "value": format_overview_value(profile.get("rows", 0), compact=True),
            "supporting_text": "Dataset"
        })

    while len(kpis) < 3:
        kpis.append({
            "label": "Product metric",
            "value": None,
            "supporting_text": "Not available in this dataset"
        })

    return kpis[:3]


def get_product_scope_message(profile):
    has_category_analysis = any(
        analysis.get("id") in {
            "sales_by_product_category",
            "profitability_by_product_category",
            "quantity_by_product_category"
        }
        and analysis.get("available")
        for analysis in profile.get("available_analyses", [])
    )

    if has_category_analysis:
        return (
            "Product analysis is currently based on product category data "
            "available in this dataset."
        )

    return None


def render_product_analysis_card(df, analysis, profile=None):
    matched_concepts = analysis.get("matched_concepts", {})
    metric_column = next(
        iter(matched_concepts.get("metrics", {}).values()),
        [None]
    )[0]
    dimension_column = matched_concepts.get("dimensions", {}).get(
        "product_category",
        [None]
    )[0]

    if not metric_column or not dimension_column:
        return False

    chart_df = aggregate_metric_by_category(df, dimension_column, metric_column)
    if chart_df.empty:
        return False

    chart_df = chart_df.sort_values(
        metric_column,
        ascending=False
    ).head(10)
    title = analysis.get("title", "Product performance")
    if analysis.get("id") == "sales_by_product_category":
        title = "Top Product Categories by Revenue"
    elif analysis.get("id") == "profitability_by_product_category":
        title = "Profit by Product Category"
    elif analysis.get("id") == "quantity_by_product_category":
        title = "Quantity by Product Category"

    with st.container(border=True):
        st.markdown(f"**{html.escape(title)}**")
        st.caption(analysis.get("business_question", "Deterministic product analysis."))
        chart_warning = get_profitability_chart_warning(profile or {}, analysis)
        if chart_warning:
            st.caption(chart_warning)
        st.plotly_chart(
            create_bar_chart(chart_df, dimension_column, metric_column),
            width="stretch",
            key=get_chart_key("plotly", st.session_state.get("active_dataset", {}).get("identity", ""), "products", analysis.get("id", "chart"))
        )

    return True


def render_product_advanced_card(analysis, profile=None):
    findings = analysis.get("findings", [])
    if not findings:
        return False

    body = "<ul style='margin:0;padding-left:1.2rem;'>"
    body += "".join(
        f"<li>{html.escape(str(finding))}</li>"
        for finding in findings[:2]
    )
    body += "</ul>"
    render_card(
        analysis.get("title", "Product intelligence"),
        body,
        accent="#9b7cff"
    )
    if profile and is_profitability_unreliable(profile) and is_profitability_analysis(analysis):
        st.caption("This analysis uses unreliable Profit values; do not interpret its category ranking as validated.")
    return True


def get_products_insight(business_insights):
    for insight in business_insights:
        if insight.get("business_area") == "Products" or insight.get("analysis_id") in {"sales_by_product_category", "profitability_by_product_category"}:
            return insight
    return None


def render_products_ai_entry(profile, dataset_name):
    with st.expander("Ask InsightFlow", expanded=False):
        st.caption("Ask a product question grounded in the available Business Knowledge.")
        with st.form("products_ai_question_form"):
            question = st.text_input(
                "What would you like to know?",
                placeholder="Which products generate the most revenue?",
                key="products_ai_question"
            )
            submitted = st.form_submit_button("Ask InsightFlow", type="primary")

        dataset_key = f"{dataset_name}:products"
        if st.session_state.get("products_ai_dataset_key") != dataset_key:
            st.session_state.products_ai_dataset_key = dataset_key
            st.session_state.products_ai_conversation_manager = ConversationManager()

        if submitted and question.strip():
            questions_used = st.session_state.get("ai_questions_used", 0)
            if can_consume_usage("ai_questions_per_session", questions_used):
                answer_question(
                    question.strip(),
                    profile,
                    conversation_manager=st.session_state.products_ai_conversation_manager
                )
                st.session_state.ai_questions_used = questions_used + 1
            else:
                st.info("The Free plan AI question limit has been reached.")

        render_ai_conversation(
            st.session_state.products_ai_conversation_manager
        )


def render_products_page(df, profile, dataset_name):
    st.header("Products")
    st.caption("Which products matter most to the business?")
    st.caption("Understand product performance, concentration, and where your portfolio deserves attention.")
    scope_message = get_product_scope_message(profile)
    if scope_message:
        st.caption(scope_message)

    if is_profitability_unreliable(profile):
        st.warning(get_profitability_reliability_warning(profile))

    kpis = get_product_kpis(profile)
    kpi_columns = st.columns(3)
    for column, kpi in zip(kpi_columns, kpis):
        with column:
            render_kpi_card(
                kpi["label"],
                kpi["value"],
                supporting_text=kpi["supporting_text"]
            )

    product_analyses, selected_advanced = get_product_page_analyses(
        profile,
        get_analysis_catalog()
    )

    st.subheader("Product analyses")
    rendered_count = 0
    for index in range(0, len(product_analyses), 2):
        columns = st.columns(2)
        for column, analysis in zip(columns, product_analyses[index:index + 2]):
            with column:
                if render_product_analysis_card(df, analysis, profile):
                    rendered_count += 1

    for analysis in selected_advanced:
        if render_product_advanced_card(analysis, profile):
            rendered_count += 1

    render_analysis_coverage("products", has_analysis=rendered_count == 4)
    render_sales_custom_analysis(
        df,
        profile,
        key_prefix="products",
        area_label="product"
    )
    render_products_ai_entry(profile, dataset_name)
    render_key_business_insight(
        get_products_insight(profile.get("business_insights", []))
    )


render_app_styles()


def render_badges(values, empty_text="None identified."):
    if not values:
        st.caption(empty_text)
        return

    badge_html = " ".join(
        (
            "<span style='display:inline-block;"
            "padding:0.2rem 0.55rem;"
            "margin:0 0.25rem 0.35rem 0;"
            "border-radius:999px;"
            "background:#eef2ff;"
            "color:#1e3a8a;"
            "font-size:0.82rem;"
            "font-weight:600;'>"
            f"{html.escape(str(value))}</span>"
        )
        for value in values
    )

    st.markdown(badge_html, unsafe_allow_html=True)


def render_card(title, body, accent="#2563eb"):
    st.markdown(
        (
            "<div style='border:1px solid rgba(148,163,184,0.24);"
            f"border-left:5px solid {accent};"
            "border-radius:8px;"
            "padding:0.75rem 0.85rem;"
            "margin-bottom:0.55rem;"
            "background:rgba(15,23,42,0.38);'>"
            f"<div style='font-weight:700;margin-bottom:0.35rem;'>{html.escape(str(title))}</div>"
            f"<div style='color:rgba(226,232,240,0.86);font-size:0.92rem;'>{body}</div>"
            "</div>"
        ),
        unsafe_allow_html=True
    )


def format_dataset_type(dataset_type):
    return get_domain_display_name(dataset_type)


def format_readiness(readiness):
    readiness_labels = {
        "ready": "Ready",
        "partially_ready": "Partially Ready",
        "not_ready": "Not Ready"
    }

    return readiness_labels.get(readiness, "Unknown")


def format_business_value(value):
    if not value:
        return "Unknown"

    return str(value).title()


def format_chart_name(chart_name):
    chart_names = {
        "line": "Line Chart",
        "bar": "Bar Chart",
        "histogram": "Histogram",
        "scatter": "Scatter Plot"
    }

    return chart_names.get(chart_name, "Chart")


def get_analysis_by_id(analysis_catalog):
    return {
        analysis.get("id"): analysis
        for analysis in analysis_catalog
    }


def get_available_analysis_by_id(available_analyses):
    return {
        analysis.get("id"): analysis
        for analysis in available_analyses
    }


def get_recommended_analysis(executive_priorities, analysis_catalog, available_analyses):
    if not executive_priorities:
        return None, None

    priority = executive_priorities[0]
    analysis_id = priority.get("analysis_id")

    return (
        get_analysis_by_id(analysis_catalog).get(analysis_id, {}),
        get_available_analysis_by_id(available_analyses).get(analysis_id, {})
    )


def get_first_matched_column(resolved_analysis, concept_type):
    matched_concepts = resolved_analysis.get("matched_concepts", {})
    concept_matches = matched_concepts.get(concept_type, {})

    for matches in concept_matches.values():
        if matches:
            return matches[0]

    return None


def get_matched_column(resolved_analysis, concept_type, concept):
    matched_concepts = resolved_analysis.get("matched_concepts", {})
    matches = matched_concepts.get(concept_type, {}).get(concept, [])

    if matches:
        return matches[0]

    return None


def get_column_index(columns, preferred_column):
    if preferred_column in columns:
        return columns.index(preferred_column)

    return 0


def summarize_one_line(text):
    if not text:
        return "No summary available."

    return str(text).split(". ")[0].strip().rstrip(".") + "."


def build_executive_brief_metric_lines(business_metrics, business_health=None):
    lines = []
    profitability_unreliable = (
        (business_health or {}).get("profitability", {}).get("reliability")
        in {"unreliable", "insufficiently_validated"}
    )
    selections = business_metrics.get("semantic_selection", {}).get("metrics", {})
    for group_name, concept, label in (
        ("sales", "sales", "Revenue"),
        ("profitability", "profitability", "Profit"),
    ):
        group = business_metrics.get(group_name, {})
        selected = group.get("selected_column")
        by_column = group.get("metrics_by_column", {})
        selection = selections.get(concept, {})
        if "selected_column" in group:
            if selected not in by_column or not is_usable_metric_value(by_column[selected].get("total")):
                detail = f"selected source {selected}" if selected else "no canonical source"
                lines.append(f"- {label}: unavailable ({detail} has no usable total).")
                continue
            metric = by_column[selected]
            metric_label = (
                f"{label} (unreliable)"
                if label == "Profit" and profitability_unreliable
                else label
            )
            lines.append(
                f"- {metric_label} ({selected}): total {metric['total']}, "
                f"average {metric.get('average')}, count {metric.get('count')}"
            )
            if selection.get("status") == "ambiguous":
                lines.append(
                    f"  Selection note: {selected} was selected from multiple "
                    "matching fields; other candidates are not included."
                )
            elif selection.get("status") == "provisional":
                lines.append(
                    f"  Selection note: confirm that {selected} represents {label.lower()}."
                )
        elif group.get("metrics_by_column"):
            # Compatibility for older profile objects that predate canonical selection.
            column, metric = next(iter(group["metrics_by_column"].items()))
            if is_usable_metric_value(metric.get("total")):
                metric_label = (
                    f"{label} (unreliable)"
                    if label == "Profit" and profitability_unreliable
                    else label
                )
                lines.append(
                    f"- {metric_label} ({column}): total {metric['total']}, "
                    f"average {metric.get('average')}, count {metric.get('count')}"
                )
        elif selection.get("status") == "unavailable":
            lines.append(f"- {label}: unavailable.")

    for group_name, label, key_name in (
        ("orders", "Orders", "distinct_counts"),
        ("customers", "Customers", "unique_counts"),
    ):
        group = business_metrics.get(group_name, {})
        counts = group.get(key_name, {})
        selected = group.get("selected_column")
        if "selected_column" in group:
            if selected in counts:
                lines.append(f"- {label} ({selected}): {counts[selected]}")
            elif group.get("available"):
                lines.append(f"- {label}: unavailable (selected identifier has no usable count).")
        else:
            for column, value in counts.items():
                lines.append(f"- {label} ({column}): {value}")
                break

    margin = business_metrics.get("margin", {})
    if margin.get("available") and is_usable_metric_value(margin.get("margin_percentage")):
        qualifier = "; unreliable" if profitability_unreliable else ""
        lines.append(f"- Margin (derived{qualifier}): {margin['margin_percentage']}%")
    elif margin:
        lines.append("- Margin: unavailable from the selected Profit and Revenue sources.")

    quality = business_metrics.get("data_quality", {})
    if quality:
        lines.append(
            "- Data quality: "
            f"null count {quality.get('null_count', 0)}, "
            f"null percentage {quality.get('null_percentage', 0)}, "
            f"duplicate count {quality.get('duplicate_count', 0)}"
        )
    return lines


def build_executive_brief(profile, plan_name=None):
    diagnosis = profile.get("business_diagnosis", {})
    business_health = profile.get("business_health", {})
    business_insights = profile.get("business_insights", [])
    advanced_retail_insights = get_visible_advanced_retail_insights(
        profile,
        plan_name
    )
    advanced_retail_insights = qualify_advanced_profitability(
        advanced_retail_insights,
        business_health
    )
    business_metrics = profile.get("business_metrics", {})
    priorities = profile.get("executive_priorities", [])
    action_plan = get_visible_executive_action_plan(
        profile.get("executive_action_plan", []),
        plan_name
    )
    lines = [
        "# InsightFlow Executive Brief",
        "",
        "## Dataset",
        f"- Business type: {format_dataset_type(diagnosis.get('dataset_type'))}",
        f"- Analysis readiness: {format_readiness(diagnosis.get('analysis_readiness'))}",
        f"- Rows: {profile.get('rows', 0)}",
        f"- Columns: {profile.get('columns', 0)}",
        f"- Missing values: {profile.get('null_count', 0)}",
        f"- Duplicate rows: {profile.get('duplicate_count', 0)}",
        f"- Business areas: {', '.join(diagnosis.get('business_areas', [])) or 'Not identified'}",
        "",
        "## Business Health"
    ]

    warnings = diagnosis.get("warnings", [])

    if warnings:
        lines.append("")
        lines.append("## Data Warnings")
        lines.extend(
            f"- {warning.get('message', 'Review this dataset.')}"
            for warning in warnings
        )

    for area, health in business_health.items():
        label = health.get("label", area)
        status = health.get("status", "unknown")
        reason = health.get("reason", "No assessment available.")
        lines.append(f"- {label}: {status}. {reason}")

    lines.append("")
    lines.append("## Business Insights")

    if business_insights:
        for insight in business_insights:
            title = insight.get("title", "Business Insight")
            finding = insight.get("finding", "No finding available.")
            recommendation = insight.get("recommendation")
            line = f"- {title}: {finding}"

            if recommendation:
                line += f" Recommendation: {recommendation}"

            lines.append(line)
    else:
        lines.append("- No deterministic business insights are available.")

    lines.append("")
    lines.append("## Advanced Retail Intelligence")

    if advanced_retail_insights:
        for analysis in advanced_retail_insights:
            findings = " ".join(analysis.get("findings", []))
            line = f"- {analysis.get('title', 'Retail Analysis')}: {findings}"
            metrics = analysis.get("metrics", {})

            if metrics:
                metric_text = "; ".join(
                    f"{label}: {value}"
                    for label, value in metrics.items()
                )
                line += f" Metrics: {metric_text}."

            lines.append(line)
    else:
        lines.append("- No advanced retail intelligence is available.")

    lines.append("")
    lines.append("## Key Metrics")

    lines.extend(
        build_executive_brief_metric_lines(business_metrics, business_health)
        or ["- No key metrics are available."]
    )

    lines.append("")
    lines.append("## Executive Priorities")

    if priorities:
        for priority in priorities:
            lines.append(
                f"- #{priority.get('priority', '-')} {priority.get('title', 'Priority')}: "
                f"{priority.get('reason', 'No reason available.')}"
            )
    else:
        lines.append("- No executive priorities are available.")

    lines.append("")
    lines.append("## Executive Action Plan")

    if action_plan:
        for action in action_plan:
            lines.append(
                f"- #{action.get('implementation_priority', '-')} "
                f"{action.get('title', 'Action')}: "
                f"{action.get('recommended_action', 'No action available.')}"
            )
    else:
        lines.append("- No deterministic action plan is available.")

    lines.append("")
    lines.append("Generated by InsightFlow from deterministic Business Knowledge.")

    return "\n".join(lines)


def get_health_display(area, health):
    status = health.get("status", "unknown")
    title = health.get("label", str(area).replace("_", " ").title())
    reason = format_business_health_reason(health.get("reason"))

    if status == "healthy":
        return title, "Healthy", reason, "#16a34a"

    if status == "attention":
        return title, "Needs Attention", reason, "#dc2626"

    return title, "Unknown", reason, "#64748b"


def format_business_health_reason(reason):
    business_friendly_reasons = {
        "Available sales metrics do not show negative averages.": (
            "Sales performance is currently showing no major negative signals."
        ),
        "Available profitability metrics do not show negative averages.": (
            "Profitability is currently showing no major negative signals."
        )
    }

    return business_friendly_reasons.get(
        reason,
        reason or "No assessment available."
    )


def render_business_health_cards(business_health):
    if not business_health:
        st.write("No business health assessment available.")
        return

    health_items = list(business_health.items())

    for index in range(0, len(health_items), 2):
        columns = st.columns(2)
        row_items = health_items[index:index + 2]

        for column, (area, health) in zip(columns, row_items):
            title, status, reason, accent = get_health_display(area, health)

            with column:
                render_card(
                    title,
                    (
                        "<div style='display:grid;gap:0.3rem;'>"
                        "<div>"
                        "<span style='font-size:0.72rem;text-transform:uppercase;"
                        "letter-spacing:0;color:rgba(226,232,240,0.62);'>Status</span><br>"
                        f"<span style='font-size:1rem;font-weight:700;color:{accent};'>"
                        f"{html.escape(status)}</span>"
                        "</div>"
                        "<div style='white-space:nowrap;overflow:hidden;text-overflow:ellipsis;'>"
                        f"{html.escape(summarize_one_line(reason))}</div>"
                        "</div>"
                    ),
                    accent=accent
                )


def format_overview_value(value, compact=False):
    if value is None:
        return "Not available"

    if compact and isinstance(value, (int, float)):
        absolute_value = abs(value)
        compact_units = ((1_000_000_000, "B"), (1_000_000, "M"))

        for divisor, suffix in compact_units:
            if absolute_value >= divisor:
                formatted_value = f"{value / divisor:,.2f}".rstrip("0").rstrip(".")
                return f"{formatted_value}{suffix}"

    if isinstance(value, float):
        return f"{value:,.2f}"

    if isinstance(value, int):
        return f"{value:,}"

    return str(value)


def get_overview_metric_label(area, column, default_label):
    normalized_column = str(column).lower()

    if area == "profitability":
        if "margin" in normalized_column and "profit" not in normalized_column:
            return "Margin"
        if "profit" in normalized_column:
            return "Profit"

    if area == "sales" and any(term in normalized_column for term in ("revenue", "sales", "sale", "amount")):
        return "Revenue"

    return default_label or str(column)


def get_overview_kpis(profile):
    business_metrics = profile.get("business_metrics", {})
    kpis = []

    metric_sources = [
        ("sales", "Sales", "total"),
        ("profitability", None, "total")
    ]

    for area, label, value_key in metric_sources:
        metric_group = business_metrics.get(area, {})
        metrics_by_column = metric_group.get("metrics_by_column", {})

        selected_column = metric_group.get("selected_column")
        if "selected_column" in metric_group:
            metric_items = (
                [(selected_column, metrics_by_column[selected_column])]
                if selected_column in metrics_by_column else []
            )
        else:
            metric_items = metrics_by_column.items()
        for column, values in metric_items:
            value = values.get(value_key)
            if is_usable_metric_value(value):
                kpis.append({
                    "label": get_overview_metric_label(area, column, label),
                    "value": format_overview_value(value, compact=True),
                    "context": get_metric_source_label(profile, area, column)
                })
                break

    customer_metrics = business_metrics.get("customers", {})
    selected_customer = customer_metrics.get("selected_column")
    customer_counts = customer_metrics.get("unique_counts", {})
    if "selected_column" in customer_metrics:
        customer_items = (
            [(selected_customer, customer_counts[selected_customer])]
            if selected_customer in customer_counts else []
        )
    else:
        customer_items = customer_counts.items()
    for column, value in customer_items:
        kpis.append({
            "label": "Customers",
            "value": format_overview_value(value, compact=True),
            "context": str(column)
        })
        break

    if len(kpis) < 4:
        kpis.append({
            "label": "Records",
            "value": format_overview_value(profile.get("rows", 0), compact=True),
            "context": "Dataset"
        })

    return kpis[:4]


def get_overview_navigation_areas():
    return list(BUSINESS_AREA_CONFIG)


def select_business_area(area):
    st.session_state.main_navigation = area


def render_explore_business_navigation():
    st.subheader("Explore Your Business")
    st.caption("Choose an area to investigate in more detail.")

    navigation_columns = st.columns(len(BUSINESS_AREA_CONFIG))
    for column, area in zip(navigation_columns, get_overview_navigation_areas()):
        with column:
            st.caption(BUSINESS_AREA_CONFIG[area]["description"])
            st.button(
                area,
                key=f"overview_navigate_{area}",
                on_click=select_business_area,
                args=(area,),
                width="stretch"
            )


def render_overview(
    profile,
    business_health,
    business_insights,
    executive_priorities,
    analysis_catalog,
    executive_action_plan,
    brief_name
):
    st.header("How is your business doing?")
    st.caption("A quick view of your business performance and what deserves attention.")
    st.caption(
        f"{profile.get('rows', 0):,} records - {profile.get('columns', 0):,} columns"
    )

    kpis = get_overview_kpis(profile)
    kpi_columns = st.columns(4)

    for column, kpi in zip(kpi_columns, kpis):
        with column:
            st.metric(kpi["label"], kpi["value"], help=kpi["context"])

    st.subheader("Business Health")
    render_business_health_cards(business_health)

    st.subheader("What Needs Attention")
    render_executive_priority_cards(executive_priorities, analysis_catalog)

    st.subheader("Key Business Insight")
    if business_insights:
        render_key_business_insight(business_insights[0])
    elif executive_priorities:
        priority = executive_priorities[0]
        render_key_business_insight({
            "title": priority.get("title", "Recommended focus"),
            "finding": priority.get("reason", "No summary available.")
        })
    else:
        render_key_business_insight()

    action_heading, brief_action = st.columns([4, 1])
    with action_heading:
        st.subheader("Recommended Actions")
    with brief_action:
        st.download_button(
            "Download Executive Brief",
            data=build_executive_brief(profile),
            file_name=f"{brief_name}_executive_brief.md",
            mime="text/markdown",
            key="executive_brief_download",
            width="stretch"
        )
    render_executive_action_plan_cards(
        get_visible_executive_action_plan(executive_action_plan)
    )

    render_explore_business_navigation()


def get_executive_priority_display(priority):
    title = priority.get("title", "Recommended Analysis")
    return f"#{priority.get('priority')} {title}"


def render_executive_priority_card(priority):

    render_card(
        get_executive_priority_display(priority),
        "",
        accent="#2563eb"
    )


def render_executive_priority_cards(executive_priorities, analysis_catalog):
    if not executive_priorities:
        st.write("No executive priorities available.")
        return

    top_priorities = executive_priorities[:3]
    remaining_priorities = executive_priorities[3:]

    for priority in top_priorities:
        render_executive_priority_card(priority)

    if remaining_priorities:
        st.caption("Additional priorities are available in the relevant business areas.")


def render_executive_action_plan_cards(executive_action_plan):
    if not executive_action_plan:
        st.caption("No deterministic action plan is available for this dataset yet.")
        return

    visible_actions = executive_action_plan[:3]

    for action in visible_actions:
        supporting_metrics = action.get("supporting_metrics", {})
        metrics_html = "".join(
            (
                "<span style='display:inline-block;margin:0 0.45rem 0.25rem 0;"
                "color:rgba(226,232,240,0.68);font-size:0.84rem;'>"
                f"<strong>{html.escape(str(label))}:</strong> "
                f"{html.escape(str(value))}</span>"
            )
            for label, value in supporting_metrics.items()
            if value is not None
        )
        impact = html.escape(str(action.get("expected_business_impact", "Unknown")))
        effort = html.escape(str(action.get("implementation_effort", "Unknown")))

        render_card(
            f"#{action.get('implementation_priority', '-')} {action.get('title', 'Executive Action')}",
            (
                "<div style='display:grid;gap:0.35rem;'>"
                f"<div>{html.escape(str(action.get('business_problem', '')))}</div>"
                "<div style='color:rgba(226,232,240,0.9);'>"
                f"<strong>Next step:</strong> {html.escape(str(action.get('recommended_action', '')))}"
                "</div>"
                "<div style='display:flex;gap:0.75rem;flex-wrap:wrap;"
                "color:rgba(226,232,240,0.68);font-size:0.86rem;'>"
                f"<span>Impact: {impact}</span><span>Effort: {effort}</span>"
                "</div>"
                f"<div style='display:flex;gap:0.75rem;flex-wrap:wrap;'>{metrics_html}</div>"
                "</div>"
            ),
            accent="#f59e0b"
        )

    if len(executive_action_plan) > len(visible_actions):
        st.caption("Additional recommended actions are included in the Executive Brief.")


def get_available_analysis_options(available_analyses):
    return [
        analysis
        for analysis in available_analyses
        if analysis.get("available")
    ]


def format_analysis_option(analysis):
    return analysis.get("title", "Recommended Analysis")


def render_business_insight_cards(business_insights):
    if not business_insights:
        st.caption("No data-driven business insights are available for this dataset yet.")
        return

    for insight in business_insights:
        supporting_metrics = insight.get("supporting_metrics", {})
        metrics_html = "".join(
            (
                "<span style='display:inline-block;margin:0 0.45rem 0.25rem 0;"
                "color:rgba(226,232,240,0.68);font-size:0.84rem;'>"
                f"<strong>{html.escape(str(label))}:</strong> "
                f"{html.escape(str(value))}</span>"
            )
            for label, value in supporting_metrics.items()
        )
        impact_category = html.escape(str(
            insight.get("impact_category", "Business Impact")
        ))
        recommendation = html.escape(str(
            insight.get("recommendation", "")
        ))

        render_card(
            insight.get("title", "Business Insight"),
            (
                "<div style='display:grid;gap:0.35rem;'>"
                f"<div>{html.escape(str(insight.get('finding', '')))}</div>"
                "<div><span style='display:inline-block;padding:0.16rem 0.48rem;"
                "border-radius:999px;border:1px solid rgba(14,165,233,0.38);"
                "background:rgba(14,165,233,0.12);color:rgba(226,232,240,0.9);"
                "font-size:0.78rem;font-weight:700;'>"
                f"{impact_category}</span></div>"
                "<div style='color:rgba(226,232,240,0.78);'>"
                f"<strong>Recommendation:</strong> {recommendation}</div>"
                "<div style='display:flex;gap:0.75rem;flex-wrap:wrap;'>"
                f"{metrics_html}"
                "</div>"
                "</div>"
            ),
            accent="#0ea5e9"
        )


def render_advanced_retail_insight_cards(advanced_retail_insights):
    if not advanced_retail_insights:
        st.caption("No advanced retail intelligence is available for this dataset yet.")
        return

    for analysis in advanced_retail_insights:
        findings = analysis.get("findings", [])
        metrics = analysis.get("metrics", {})
        findings_html = "".join(
            f"<li>{html.escape(str(finding))}</li>"
            for finding in findings
        )
        metrics_html = "".join(
            (
                "<span style='display:inline-block;margin:0 0.45rem 0.25rem 0;"
                "color:rgba(226,232,240,0.68);font-size:0.84rem;'>"
                f"<strong>{html.escape(str(label))}:</strong> "
                f"{html.escape(str(value))}</span>"
            )
            for label, value in metrics.items()
            if value is not None
        )

        render_card(
            analysis.get("title", "Advanced Retail Analysis"),
            (
                "<div style='display:grid;gap:0.35rem;'>"
                f"<div style='color:rgba(226,232,240,0.68);font-size:0.84rem;'>"
                f"Grain: {html.escape(str(analysis.get('grain', 'business area')))} - "
                f"Metric: {html.escape(str(analysis.get('metric', 'metric')))}</div>"
                f"<ul style='margin:0;padding-left:1.2rem;'>{findings_html}</ul>"
                f"<div style='display:flex;gap:0.75rem;flex-wrap:wrap;'>{metrics_html}</div>"
                "</div>"
            ),
            accent="#14b8a6"
        )


def render_business_metrics_summary(business_metrics):
    summary_rows = []

    for area, metrics in business_metrics.items():
        if "metrics_by_column" in metrics:
            for column, values in metrics["metrics_by_column"].items():
                summary_rows.append({
                    "Area": area,
                    "Column": column,
                    "Total": values.get("total"),
                    "Average": values.get("average"),
                    "Count": values.get("count")
                })

        elif "unique_counts" in metrics:
            for column, unique_count in metrics["unique_counts"].items():
                summary_rows.append({
                    "Area": area,
                    "Column": column,
                    "Unique Count": unique_count
                })

        else:
            summary_rows.append({
                "Area": area,
                "Null Count": metrics.get("null_count"),
                "Null Percentage": metrics.get("null_percentage"),
                "Duplicate Count": metrics.get("duplicate_count")
            })

    if not summary_rows:
        st.write("No business metrics available.")
        return

    st.dataframe(
        pd.DataFrame(summary_rows),
        width="stretch",
        hide_index=True
    )


def render_business_health_summary(business_health):
    health_rows = []

    for area, health in business_health.items():
        health_rows.append({
            "Area": area,
            "Status": health.get("status"),
            "Reason": health.get("reason")
        })

    if not health_rows:
        st.write("No business health assessment available.")
        return

    st.dataframe(
        pd.DataFrame(health_rows),
        width="stretch",
        hide_index=True
    )


def render_executive_priorities(executive_priorities):
    if not executive_priorities:
        st.write("No executive priorities available.")
        return

    st.dataframe(
        pd.DataFrame(executive_priorities),
        width="stretch",
        hide_index=True
    )


def render_developer_debug(
    df,
    profile,
    meaningful_numeric,
    meaningful_categorical,
    business_metrics,
    data_types,
    statistics
):
    with st.expander("Developer Debug"):
        st.write("Raw Data Preview")
        st.dataframe(df.head(), width="stretch")

        st.write("Data Types")
        st.dataframe(data_types, width="stretch")

        st.write("Descriptive Statistics")
        st.dataframe(statistics, width="stretch")

        st.write("Business Metrics Detail")
        render_business_metrics_summary(business_metrics)

        st.write("Semantic Classification")
        debug_col1, debug_col2, debug_col3 = st.columns(3)

        with debug_col1:
            st.caption("Identifier Columns")
            render_badges(profile["identifier_columns"])

        with debug_col2:
            st.caption("Meaningful Numeric Columns")
            render_badges(meaningful_numeric)

        with debug_col3:
            st.caption("Meaningful Categorical Columns")
            render_badges(meaningful_categorical)

        st.write("Column Cardinality")
        st.dataframe(
            pd.DataFrame(
                profile["cardinality"].items(),
                columns=["Column", "Unique Values"]
            ),
            width="stretch",
            hide_index=True
        )

        st.write("Top Categories")
        for column, categories in profile["top_categories"].items():
            st.caption(column)
            st.dataframe(
                pd.DataFrame(
                    categories.items(),
                    columns=["Category", "Percentage"]
                ),
                width="stretch",
                hide_index=True
            )


def render_ai_answer(answer):
    """Render the structured answer returned by an AI provider."""
    sections = str(answer or "").split("\n\n")

    for section in sections:
        title, separator, body = section.partition("\n")

        if separator and title in {
            "Answer",
            "Supporting Evidence",
            "Business Context",
            "Recommended Action"
        }:
            st.markdown(f"**{title}**\n\n{body}")
        else:
            st.markdown(section)


def render_ai_conversation(conversation_manager):
    for message in conversation_manager.get_history():
        role = message.get("role")
        content = message.get("content", "")

        if role not in {"user", "assistant"} or not content:
            continue

        with st.chat_message(role):
            if role == "assistant":
                render_ai_answer(content)
            else:
                st.markdown(content)


def render_see_pro(key, title, description):
    if get_current_plan() == PRO_PLAN:
        return

    st.caption(description)

    if st.button("See Pro", key=key):
        st.session_state.pro_details_visible = True

    if st.session_state.get("pro_details_visible"):
        render_card(
            title,
            "Example preview - demonstration only, not calculated from your dataset.",
            accent="#a855f7"
        )
        st.button("Coming Soon", key=f"{key}_coming_soon", disabled=True)


landing_placeholder = st.empty()
uploaded_file = st.file_uploader(
    "Upload a CSV or Excel file",
    type=["csv", "xlsx"],
    key=f"dataset_upload_{st.session_state.get('dataset_upload_version', 0)}"
)

if uploaded_file is None:
    render_landing_header(landing_placeholder)
    landing_placeholder.markdown('<div class="if-upload-label">Start with your business data</div>', unsafe_allow_html=True)
    landing_placeholder.caption("CSV or XLSX files - no login required to try InsightFlow")
    landing_placeholder.markdown(
        '<div class="if-scope"><strong>Currently optimized for</strong><br>'
        'Sales - Retail - E-commerce - Products - Customers<br>'
        'Other business datasets can still be explored, but available analysis may be limited.</div>',
        unsafe_allow_html=True
    )

if uploaded_file is not None:
    dataset_key, uploaded_bytes = get_dataset_identity(uploaded_file)
    datasets_used = st.session_state.get("datasets_used", [])

    if dataset_key not in datasets_used:
        if not can_consume_usage("datasets_per_session", len(datasets_used)):
            st.info("The Free plan dataset limit has been reached.")
            render_see_pro(
                "dataset_limit_pro",
                "Unlock more workspace capacity",
                "Pro is designed for larger recurring analysis workflows."
            )
            st.stop()

        st.session_state.datasets_used = [*datasets_used, dataset_key]

    cached_dataset = st.session_state.get("active_dataset")
    if not cached_dataset or cached_dataset.get("identity") != dataset_key:
        # A dataset replacement invalidates every dataset-dependent artifact.
        clear_dataset_session_state()
        st.session_state.pop("active_dataset", None)
        try:
            from io import BytesIO
            uploaded_for_load = BytesIO(uploaded_bytes)
            uploaded_for_load.name = uploaded_file.name
            df = load_data(uploaded_for_load)
            profile = build_profile(df)
        except DataLoadingError as error:
            st.error(str(error))
            st.stop()
        st.session_state.active_dataset = {
            "identity": dataset_key,
            "filename": uploaded_file.name,
            "file_type": uploaded_file.name.rsplit(".", 1)[-1].lower(),
            "df": df,
            "profile": profile,
        }
    else:
        df = cached_dataset["df"]
        profile = cached_dataset["profile"]

    st.success("File loaded successfully.")
    render_dataset_header(uploaded_file)
    active_page = render_main_navigation()

    meaningful_numeric = profile["meaningful_numeric_columns"]
    meaningful_categorical = profile["meaningful_categorical_columns"]
    data_types = get_data_types(df)
    developer_mode = os.getenv("INSIGHTFLOW_DEVELOPER_MODE", "").strip().lower() in {"1", "true", "yes"}
    statistics = get_statistics(df) if developer_mode else None

    if active_page != "Overview":
        if active_page == "Sales":
            render_sales_page(
                df,
                profile,
                uploaded_file.name
            )
        elif active_page == "Profitability":
            render_profitability_page(
                df,
                profile,
                uploaded_file.name
            )
        elif active_page == "Customers":
            render_customers_page(
                df,
                profile,
                uploaded_file.name
            )
        elif active_page == "Products":
            render_products_page(
                df,
                profile,
                uploaded_file.name
            )
        else:
            render_business_area_page(
                active_page,
                profile,
                profile.get("business_insights", [])
            )
        st.stop()

    business_diagnosis = profile.get("business_diagnosis", {})
    dataset_type = business_diagnosis.get("dataset_type")
    domain_is_supported = is_supported_domain(dataset_type)
    business_metrics = profile.get("business_metrics", {})
    business_health = profile.get("business_health", {})
    business_insights = profile.get("business_insights", [])
    executive_priorities = profile.get("executive_priorities", [])
    analysis_catalog = get_analysis_catalog()
    brief_name = uploaded_file.name.rsplit(".", 1)[0].strip() or "insightflow"
    render_overview(
        profile,
        business_health,
        business_insights,
        executive_priorities,
        analysis_catalog,
        profile.get("executive_action_plan", []),
        brief_name
    )

    if not domain_is_supported:
        st.info(
            "Business recommendations are not yet available for this domain. "
            "You can still review the available overview and ask questions."
        )

    st.subheader("Ask InsightFlow")
    st.caption(
        "Mock Mode - deterministic InsightFlow responses"
        if get_current_plan() == FREE_PLAN
        else "Configured AI provider - grounded in deterministic InsightFlow knowledge"
    )

    if st.session_state.get("ai_dataset_key") != dataset_key:
        st.session_state.ai_dataset_key = dataset_key
        st.session_state.ai_conversation_manager = ConversationManager()
        st.session_state.ai_question = ""
    elif "ai_conversation_manager" not in st.session_state:
        st.session_state.ai_conversation_manager = ConversationManager()

    suggested_questions = get_suggested_questions(
        profile.get("business_knowledge", {})
    )

    if suggested_questions:
        st.caption("Start with a business question")
        suggestion_columns = st.columns(min(len(suggested_questions), 2))

        for index, suggestion in enumerate(suggested_questions):
            with suggestion_columns[index % len(suggestion_columns)]:
                if st.button(
                    suggestion,
                    key=f"ai_suggestion_{index}",
                    width="stretch"
                ):
                    st.session_state.ai_question = suggestion
                    st.rerun()
    else:
        st.caption("No business suggestions available for this domain.")

    with st.form("ai_question_form", clear_on_submit=True):
        question = st.text_input(
            "Ask a business question about your data",
            key="ai_question"
        )
        submitted = st.form_submit_button("Ask InsightFlow", type="primary")

    answer_generated = False

    if submitted and question.strip():
        ai_questions_used = st.session_state.get("ai_questions_used", 0)

        if can_consume_usage("ai_questions_per_session", ai_questions_used):
            answer_question(
                question.strip(),
                profile,
                conversation_manager=st.session_state.ai_conversation_manager
            )
            st.session_state.ai_questions_used = ai_questions_used + 1
            answer_generated = True
        else:
            st.info("The Free plan AI question limit has been reached.")
            render_see_pro(
                "ai_limit_pro",
                "Continue the conversation with Pro",
                "Pro is designed for deeper, recurring business conversations."
            )

    render_ai_conversation(st.session_state.ai_conversation_manager)

    if (
        answer_generated
        and get_current_plan() == FREE_PLAN
        and not profile.get("advanced_retail_insights")
    ):
        render_see_pro(
            "ai_pro_discovery",
            "Unlock more decision support",
            "Pro will extend the explanation layer around your business knowledge."
        )

    if developer_mode:
        render_developer_debug(
            df,
            profile,
            meaningful_numeric,
            meaningful_categorical,
            business_metrics,
            data_types,
            statistics
        )
