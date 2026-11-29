import math
import pandas as pd
from src.finite_values import finite_numeric_rows


RETAIL_DATASET_TYPES = {
    "transactional_sales_dataset"
}
MAX_INSIGHTS = 6


def get_available_analysis(available_analyses, analysis_id):
    for analysis in available_analyses:
        if analysis.get("id") == analysis_id and analysis.get("available"):
            return analysis

    return None


def get_matched_column(analysis, concept_type, concept):
    if not analysis:
        return None

    matches = (
        analysis
        .get("matched_concepts", {})
        .get(concept_type, {})
        .get(concept, [])
    )

    if matches:
        return matches[0]

    return None


def get_metric_total(business_metrics, metric_group, column):
    metrics = (
        business_metrics
        .get(metric_group, {})
        .get("metrics_by_column", {})
        .get(column, {})
    )

    return metrics.get("total")


def format_number(value):
    if value is None:
        return "n/a"

    if abs(value) >= 1000:
        return f"{value:,.0f}"

    return f"{value:,.2f}"


def format_percent(value):
    if value and 0 < abs(value) < 0.1:
        return "<0.1%" if value > 0 else ">-0.1%"
    return f"{value:.1f}%"


def make_insight(
    title,
    finding,
    impact_category,
    recommendation,
    supporting_metrics,
    analysis_id=None,
    business_area=None
):
    return {
        "id": f"{analysis_id}:{title.lower().replace(' ', '_')}" if analysis_id else None,
        "analysis_id": analysis_id,
        "business_area": business_area,
        "title": title,
        "finding": finding,
        "impact_category": impact_category,
        "recommendation": recommendation,
        "supporting_metrics": supporting_metrics
    }


def clean_grouped_data(df, dimension_column, metric_column):
    if (
        df is None
        or dimension_column not in df.columns
        or metric_column not in df.columns
    ):
        return pd.DataFrame()

    clean_df = finite_numeric_rows(df, [dimension_column], [metric_column])

    if clean_df.empty:
        return pd.DataFrame()

    grouped = (
        clean_df
        .groupby(dimension_column, dropna=True)[metric_column]
        .sum()
        .sort_values(ascending=False)
    )
    if not all(math.isfinite(float(value)) for value in grouped):
        return pd.Series(dtype="float64")
    return grouped


def build_market_insights(df, dimension_column, metric_column, business_metrics):
    grouped = clean_grouped_data(df, dimension_column, metric_column)

    if len(grouped) < 2:
        return []

    # A market share is interpretable only when the included sales total is
    # positive and does not mix negative returns with sales.
    if (
        (grouped <= 0).any()
        or not math.isfinite(float(grouped.sum()))
        or float(grouped.sum()) <= 0
    ):
        return []

    top_market = grouped.index[0]
    weak_market = grouped.index[-1]
    top_sales = float(grouped.iloc[0])
    weak_sales = float(grouped.iloc[-1])
    # Use the same included rows as the grouped result. Rows without a market
    # are excluded from both numerator and denominator.
    total_sales = float(grouped.sum())

    if total_sales == 0 or not math.isfinite(total_sales):
        return []

    top_share = (top_sales / total_sales) * 100
    weak_share = (weak_sales / total_sales) * 100
    tied_top = len(grouped) > 1 and top_sales == float(grouped.iloc[1])
    tied_bottom = len(grouped) > 1 and weak_sales == float(grouped.iloc[-2])
    if tied_top or tied_bottom:
        return []
    title = "Largest Market by Sales" if top_share < 50 else "Sales Concentration"
    recommendation = "Compare market sales with profitability and data coverage before changing commercial plans."

    return [
        make_insight(
            title,
            (
                f"{top_market} has the highest recorded sales among markets "
                f"with reported geography ({format_percent(top_share)} of that total)."
            ),
            "Sales Comparison",
            recommendation,
            {
                str(top_market): f"Sales: {format_number(top_sales)}",
                "Sales Share": format_percent(top_share)
            },
            analysis_id="sales_by_geography",
            business_area="Sales"
        ),
        make_insight(
            "Lowest Recorded Market Sales",
            (
                f"{weak_market} has the lowest recorded sales among markets "
                f"with reported geography ({format_percent(weak_share)} of that total)."
            ),
            "Market Opportunity",
            (
                "Check data coverage and compare profitability before interpreting this difference."
            ),
            {
                str(weak_market): f"Sales: {format_number(weak_sales)}",
                "Sales Share": format_percent(weak_share)
            },
            analysis_id="sales_by_geography",
            business_area="Sales"
        )
    ]


def build_product_opportunity_insight(
    df,
    dimension_column,
    metric_column,
    business_metrics
):
    grouped = clean_grouped_data(df, dimension_column, metric_column)

    if len(grouped) < 2:
        return None

    top_product = grouped.index[0]
    top_sales = float(grouped.iloc[0])
    if len(grouped) > 1 and top_sales == float(grouped.iloc[1]):
        return None
    if (grouped < 0).any():
        return None
    total_sales = float(grouped.sum())

    if total_sales == 0 or not math.isfinite(total_sales):
        return None

    top_share = (top_sales / total_sales) * 100

    return make_insight(
        "Top Revenue Product Category",
        (
            f"{top_product} has the highest recorded category revenue and "
            f"accounts for {format_percent(top_share)} of sales with a category recorded."
        ),
        "Product Performance",
        (
            "Review availability and profitability for this category before changing inventory or campaign plans."
        ),
        {
            str(top_product): f"Sales: {format_number(top_sales)}",
            "Sales Share": format_percent(top_share)
        },
        analysis_id="sales_by_product_category",
        business_area="Products"
    )


def build_profitability_risk_insight(df, dimension_column, metric_column):
    grouped = clean_grouped_data(df, dimension_column, metric_column)

    if len(grouped) < 2:
        return None

    if (grouped >= 0).all():
        return None
    weak_product = grouped.index[-1]
    weak_profit = float(grouped.iloc[-1])

    return make_insight(
        "Profitability Risk",
        (
            f"{weak_product} has the lowest recorded total profit among the "
            "available product categories."
        ),
        "Profitability Risk",
        (
            "Review pricing strategy, discounts and operating costs for this "
            "category."
        ),
        {
            str(weak_product): f"Profit: {format_number(weak_profit)}"
        },
        analysis_id="profitability_by_product_category",
        business_area="Products"
    )


def build_customer_opportunity_insight(df, dimension_column, metric_column):
    grouped = clean_grouped_data(df, dimension_column, metric_column)

    if len(grouped) < 2:
        return None

    best_name = grouped.index[0]
    worst_name = grouped.index[-1]
    best_value = float(grouped.iloc[0])
    worst_value = float(grouped.iloc[-1])
    difference = best_value - worst_value

    if difference == 0 or not math.isfinite(difference):
        return None

    return make_insight(
        "Customer Segment Sales Comparison",
        (
            f"Recorded sales differ by {format_number(difference)} between {best_name} and {worst_name}; "
            "this comparison does not establish why the difference exists."
        ),
        "Customer Opportunity",
        (
            "Compare segment profitability and customer counts before changing campaign or acquisition plans."
        ),
        {
            str(best_name): f"Sales: {format_number(best_value)}",
            str(worst_name): f"Sales: {format_number(worst_value)}"
        },
        analysis_id="sales_by_customer_segment",
        business_area="Customers"
    )


def build_discount_impact_insight(df, discount_column, profit_column):
    if (
        df is None
        or discount_column not in df.columns
        or profit_column not in df.columns
    ):
        return None

    clean_df = finite_numeric_rows(df, [], [discount_column, profit_column])

    if len(clean_df) < 4 or clean_df[discount_column].nunique() < 2:
        return None

    median_discount = clean_df[discount_column].median()
    low_discount_profit = clean_df[
        clean_df[discount_column] <= median_discount
    ][profit_column].mean()
    high_discount_profit = clean_df[
        clean_df[discount_column] > median_discount
    ][profit_column].mean()

    if (
        pd.isna(low_discount_profit) or pd.isna(high_discount_profit)
        or not math.isfinite(float(low_discount_profit))
        or not math.isfinite(float(high_discount_profit))
    ):
        return None

    difference = float(high_discount_profit - low_discount_profit)
    if not math.isfinite(difference):
        return None

    if difference == 0:
        return None

    if difference < 0:
        return make_insight(
            "Business Risk",
            (
            "Records above the median discount have lower average profit than records at or below it; this is an association, not evidence of causation."
            ),
            "Cost Risk",
            "Review these records and compare product mix and order size before changing discount policy.",
            {
                "Low-discount profit": format_number(float(low_discount_profit)),
                "High-discount profit": format_number(float(high_discount_profit))
            },
            analysis_id="discount_vs_profitability",
            business_area="Profitability"
        )

    return make_insight(
        "Efficiency Opportunity",
        (
        "Records above the median discount have higher average profit than records at or below it; this is an association, not evidence of causation."
        ),
        "Efficiency Opportunity",
        (
        "Review product mix and order size before drawing conclusions about discount effectiveness."
        ),
        {
            "Low-discount profit": format_number(float(low_discount_profit)),
            "High-discount profit": format_number(float(high_discount_profit))
        },
        analysis_id="discount_vs_profitability",
        business_area="Profitability"
    )


def append_if_present(insights, insight):
    if insight:
        insights.append(insight)


def build_retail_sales_insights(profile, df):
    business_metrics = profile.get("business_metrics", {})
    available_analyses = profile.get("available_analyses", [])
    insights = []

    sales_by_geography = get_available_analysis(
        available_analyses,
        "sales_by_geography"
    )
    sales_geo_column = get_matched_column(
        sales_by_geography,
        "dimensions",
        "geography"
    )
    sales_column = get_matched_column(
        sales_by_geography,
        "metrics",
        "sales"
    )

    if sales_geo_column and sales_column:
        insights.extend(
            build_market_insights(
                df,
                sales_geo_column,
                sales_column,
                business_metrics
            )
        )

    sales_by_product = get_available_analysis(
        available_analyses,
        "sales_by_product_category"
    )
    product_column = get_matched_column(
        sales_by_product,
        "dimensions",
        "product_category"
    )
    product_sales_column = get_matched_column(
        sales_by_product,
        "metrics",
        "sales"
    )

    if product_column and product_sales_column:
        append_if_present(
            insights,
            build_product_opportunity_insight(
                df,
                product_column,
                product_sales_column,
                business_metrics
            )
        )

    profitability_by_product = get_available_analysis(
        available_analyses,
        "profitability_by_product_category"
    )
    profit_product_column = get_matched_column(
        profitability_by_product,
        "dimensions",
        "product_category"
    )
    profit_column = get_matched_column(
        profitability_by_product,
        "metrics",
        "profitability"
    )

    if profit_product_column and profit_column:
        append_if_present(
            insights,
            build_profitability_risk_insight(
                df,
                profit_product_column,
                profit_column
            )
        )

    sales_by_segment = get_available_analysis(
        available_analyses,
        "sales_by_customer_segment"
    )
    segment_column = get_matched_column(
        sales_by_segment,
        "dimensions",
        "customer_segment"
    )
    segment_sales_column = get_matched_column(
        sales_by_segment,
        "metrics",
        "sales"
    )

    append_if_present(
        insights,
        build_customer_opportunity_insight(
            df,
            segment_column,
            segment_sales_column
        )
    )

    discount_analysis = get_available_analysis(
        available_analyses,
        "discount_vs_profitability"
    )
    discount_column = get_matched_column(
        discount_analysis,
        "metrics",
        "discount"
    )
    discount_profit_column = get_matched_column(
        discount_analysis,
        "metrics",
        "profitability"
    )

    append_if_present(
        insights,
        build_discount_impact_insight(
            df,
            discount_column,
            discount_profit_column
        )
    )

    return insights[:MAX_INSIGHTS]


def build_business_insights(profile, df):
    dataset_type = (
        profile
        .get("business_diagnosis", {})
        .get("dataset_type")
    )

    if dataset_type not in RETAIL_DATASET_TYPES:
        return []

    insights = build_retail_sales_insights(profile, df)
    health = profile.get("business_health", {}).get("profitability", {})
    if health.get("reliability") not in {"unreliable", "insufficiently_validated"}:
        return insights

    qualified = []
    for original in insights:
        insight = dict(original)
        analysis_id = insight.get("analysis_id")
        if analysis_id == "profitability_by_product_category":
            insight["finding"] = (
                str(insight.get("finding", ""))
                + " This profitability ranking is unreliable and should not be treated as validated."
            )
            insight["recommendation"] = (
                "Validate the Profit and Sales data before taking category-level pricing, discount or operating-cost action."
            )
        elif analysis_id == "discount_vs_profitability":
            insight["finding"] = (
                str(insight.get("finding", ""))
                + " Profitability data is unreliable, so this comparison should not guide discount decisions."
            )
            insight["recommendation"] = (
                "Validate the Profit and Sales data before drawing conclusions about discount effectiveness or changing discount policy."
            )
        elif analysis_id == "sales_by_customer_segment":
            insight["recommendation"] = (
                "Compare recorded segment sales and customer counts before changing campaign or acquisition plans."
            )
        elif analysis_id in {"sales_by_product_category", "sales_by_geography"}:
            # Retain the Sales-based recommendation while making its profitability
            # dependency explicitly conditional on validated Profit inputs.
            insight["recommendation"] = str(
                insight.get("recommendation", "")
            ).replace("profitability", "validated profitability information")
        qualified.append(insight)
    return qualified
