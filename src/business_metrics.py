import pandas as pd

from src.business_catalog import (
    BUSINESS_CONCEPT_KEYWORDS,
    PROFITABILITY_METRIC_KEYWORDS,
    SALES_METRIC_KEYWORDS,
    is_monetary_profit_column,
    is_rate_like_column,
)


# Order-delimiting column keywords used to identify a valid distinct-order
# denominator for transactional Sales datasets.
ORDER_IDENTIFIER_KEYWORDS = ["order", "invoice", "transaction"]
IDENTIFIER_NAME_MARKERS = (" id", " number", " no", " code", " key", " uuid", " guid")


def normalize_column_name(column_name):
    return str(column_name).lower().replace("_", " ").replace("-", " ")


def column_matches_keywords(column_name, keywords):
    normalized_name = normalize_column_name(column_name)

    return any(keyword in normalized_name for keyword in keywords)


def find_columns_by_keywords(columns, keywords):
    return [
        column
        for column in columns
        if column_matches_keywords(column, keywords)
    ]


def find_business_numeric_columns(profile, keywords):
    columns = find_columns_by_keywords(
        profile.get("meaningful_numeric_columns", []),
        keywords
    )

    for column in find_columns_by_keywords(profile.get("numeric_columns", []), keywords):
        if column not in columns:
            columns.append(column)

    return columns


def calculate_numeric_column_metrics(df, column):
    if df is None or column not in df.columns:
        return None

    series = df[column].replace([float("inf"), float("-inf")], pd.NA).dropna()

    if series.empty:
        return None

    return {
        "total": round(float(series.sum()), 2),
        "average": round(float(series.mean()), 2),
        "min": round(float(series.min()), 2),
        "max": round(float(series.max()), 2),
        "count": int(series.count())
    }


def rank_named_column(column, concept):
    """Prefer explicit business terms; keep generic Amount as a marked fallback."""
    name = normalize_column_name(column)
    compact = " ".join(name.split())
    if concept == "sales":
        excluded = ("profit", "margin", "discount", "tax", "cost", "price", "quantity", "unit", "rate", "percent", "pct", "ratio", "rank", "score", "index", "volume", "average", "avg", "records", "order", "transaction", "forecast", "target", "budget", "growth", "variance", "change", " per ")
        if any(term in compact for term in excluded) or "count" in compact.split():
            return 100
        if "revenue" in compact:
            return 0 if compact in {"revenue", "net revenue", "total revenue", "gross revenue"} else 1
        if "sales" in compact or "sale" in compact:
            return 2 if compact in {"sales", "sale", "net sales", "total sales", "gross sales"} else 3
        if "amount" in compact:
            return 10
        return 100
    if concept == "profitability":
        if not is_monetary_profit_column(column):
            return 100
        if (
            any(term in compact for term in ("average", "avg", "forecast", "target", "budget", "growth", "variance", "change"))
            or " per " in f" {compact} "
        ):
            return 100
        if compact in {"profit", "net profit", "gross profit", "operating profit"}:
            return 0 if compact == "profit" else 1
        return 2
    return 0


def select_metric_column(columns, concept):
    ranked = sorted(
        ((rank_named_column(column, concept), index, column)
         for index, column in enumerate(columns)),
        key=lambda item: (item[0], item[1])
    )
    ranked = [item for item in ranked if item[0] < 100]
    if not ranked:
        return {
            "column": None, "candidates": [], "available": False,
            "status": "unavailable", "aggregation": "sum", "unit": "unknown",
            "reason": f"No numeric {concept} field with a supported name was found."
        }
    selected = ranked[0][2]
    generic_amount = concept == "sales" and ranked[0][0] == 10
    alternatives = [item[2] for item in ranked[1:]]
    status = "provisional" if generic_amount else "selected"
    reason = (
        "A generic Amount field is the only available sales-like field; confirm that it represents revenue."
        if generic_amount else None
    )
    if alternatives:
        status = "ambiguous" if not generic_amount else "provisional"
        reason = (
            (reason + " " if reason else "")
            + "Other matching fields were not combined; the highest-ranked field was selected."
        )
    return {
        "column": selected, "candidates": [selected, *alternatives],
        "available": True, "status": status, "aggregation": "sum",
        "unit": "unknown", "reason": reason
    }


def _pick_dimension(columns, concept):
    keywords = BUSINESS_CONCEPT_KEYWORDS.get("dimensions", {}).get(concept, [])
    matches = find_columns_by_keywords(columns, keywords)
    if not matches:
        return None
    # Prefer a column naming the full concept, then retain original column order.
    return sorted(matches, key=lambda column: (
        0 if concept.replace("_", " ") in normalize_column_name(column) else 1,
        columns.index(column)
    ))[0]


def build_semantic_selection(profile, df):
    numeric_columns = list(dict.fromkeys(
        profile.get("meaningful_numeric_columns", [])
        + profile.get("numeric_columns", [])
    ))
    profit_columns = [column for column in numeric_columns if rank_named_column(column, "profitability") < 100]
    sales_columns = [column for column in numeric_columns if rank_named_column(column, "sales") < 100]
    sales = select_metric_column(sales_columns, "sales")
    profit = select_metric_column(profit_columns, "profitability")

    identifiers = list(dict.fromkeys(
        profile.get("meaningful_categorical_columns", [])
        + profile.get("identifier_columns", [])
    ))
    valid_orders = []
    for column in find_columns_by_keywords(identifiers, ORDER_IDENTIFIER_KEYWORDS):
        name = f" {normalize_column_name(column)}"
        if (any(marker in name for marker in IDENTIFIER_NAME_MARKERS)
                or normalize_column_name(column).strip() in {"order", "invoice", "transaction"}):
            valid_orders.append(column)
    valid_customers = []
    for column in find_columns_by_keywords(identifiers, ["customer", "client", "consumer"]):
        name = normalize_column_name(column)
        if any(term in name for term in ("segment", "group", "type", "category", "status")):
            continue
        valid_customers.append(column)

    def selected_identifier(columns):
        if not columns:
            return {"column": None, "candidates": [], "available": False, "status": "unavailable", "aggregation": "distinct_count", "unit": "records", "reason": "No valid identifier was found."}
        def score(column):
            name = normalize_column_name(column)
            return (0 if " id" in f" {name}" else 1, len(name.split()), columns.index(column))
        chosen = min(columns, key=score)
        return {"column": chosen, "candidates": columns, "available": True, "status": "selected" if len(columns) == 1 else "ambiguous", "aggregation": "distinct_count", "unit": "records", "reason": None if len(columns) == 1 else "Multiple identifiers matched; only the highest-ranked identifier is counted."}

    dimensions = {}
    dimension_columns = list(dict.fromkeys(identifiers + ([profile.get("date_column")] if profile.get("date_column") else [])))
    for concept in BUSINESS_CONCEPT_KEYWORDS.get("dimensions", {}):
        column = _pick_dimension(dimension_columns, concept)
        if column:
            dimensions[concept] = column
    dimensions["time"] = profile.get("date_column")
    return {
        "metrics": {"sales": sales, "profitability": profit},
        "identifiers": {"orders": selected_identifier(valid_orders), "customers": selected_identifier(valid_customers)},
        "dimensions": dimensions
    }


def build_column_metric_group(df, columns, selected_column=None):
    metrics_by_column = {}

    for column in columns:
        column_metrics = calculate_numeric_column_metrics(df, column)

        if column_metrics is not None:
            metrics_by_column[column] = column_metrics

    return {
        "available": bool(columns),
        "columns": columns,
        "selected_column": selected_column,
        "metrics_by_column": metrics_by_column
    }


def build_numeric_metric_group(profile, df, keywords):
    columns = find_business_numeric_columns(profile, keywords)

    return build_column_metric_group(df, columns)


def find_monetary_profit_columns(profile):
    return [
        column
        for column in find_business_numeric_columns(
            profile,
            PROFITABILITY_METRIC_KEYWORDS
        )
        if rank_named_column(column, "profitability") < 100
    ]


def find_sales_columns(profile, excluded_columns):
    return [
        column
        for column in find_business_numeric_columns(
            profile,
            SALES_METRIC_KEYWORDS
        )
        if (
            column not in excluded_columns
            and rank_named_column(column, "sales") < 100
        )
    ]


def build_derived_margin(sales_group, profitability_group, df=None):
    profit_column = None
    profit_total = None

    selected_profit = profitability_group.get("selected_column")
    profit_items = profitability_group.get("metrics_by_column", {}).items()
    if selected_profit:
        profit_items = [(selected_profit, profitability_group["metrics_by_column"].get(selected_profit, {}))]
    for column, values in profit_items:
        if values.get("total") is not None:
            profit_column = column
            profit_total = values["total"]
            break

    revenue_column = None
    revenue_total = None

    selected_sales = sales_group.get("selected_column")
    sales_items = sales_group.get("metrics_by_column", {}).items()
    if selected_sales:
        sales_items = [(selected_sales, sales_group["metrics_by_column"].get(selected_sales, {}))]
    for column, values in sales_items:
        if values.get("total") is not None:
            revenue_column = column
            revenue_total = values["total"]
            break

    if profit_total is None or revenue_total is None:
        return {
            "available": False,
            "margin_percentage": None,
            "profit_column": profit_column,
            "revenue_column": revenue_column,
            "reason": "Profit and Revenue totals are required to derive Margin."
        }

    matched_row_count = None
    if df is not None and profit_column in df.columns and revenue_column in df.columns:
        paired = df[[profit_column, revenue_column]].replace(
            [float("inf"), float("-inf")], pd.NA
        ).dropna()
        matched_row_count = int(len(paired))
        if paired.empty:
            return {
                "available": False,
                "margin_percentage": None,
                "profit_column": profit_column,
                "revenue_column": revenue_column,
                "matched_row_count": 0,
                "reason": "No rows contain both Profit and Revenue values."
            }
        profit_total = float(paired[profit_column].sum())
        revenue_total = float(paired[revenue_column].sum())

    if revenue_total <= 0:
        return {
            "available": False,
            "margin_percentage": None,
            "profit_column": profit_column,
            "revenue_column": revenue_column,
            "matched_row_count": matched_row_count,
            "reason": "Revenue total is zero or negative, so Margin cannot be derived."
        }

    return {
        "available": True,
        "margin_percentage": round(
            (profit_total / revenue_total) * 100,
            2
        ),
        "profit_column": profit_column,
        "revenue_column": revenue_column,
        "matched_row_count": matched_row_count,
        "unit_validation": "unverified",
        "reason": None
    }


def assess_profitability_reliability(df, sales_column, profit_column):
    """Flag row-level profit magnitudes above sales as a review signal.

    A transaction profit/loss magnitude greater than its positive sales value
    implies an absolute margin above 100%. This is a transparent plausibility
    check, not a claim that such a record is impossible; negative profits are
    retained and only flagged when their magnitude exceeds sales.
    """
    if df is None or sales_column not in df.columns or profit_column not in df.columns:
        return {
            "available": False,
            "status": "insufficient_data",
            "reason": "Matched Sales and Profit rows are unavailable for reliability checks.",
            "checked_row_count": 0,
            "anomaly_row_count": 0,
            "rule": "For positive Sales, flag rows where absolute Profit exceeds Sales (absolute margin above 100%)."
        }

    paired = df[[sales_column, profit_column]].replace(
        [float("inf"), float("-inf")], pd.NA
    ).dropna()
    eligible = paired[paired[sales_column] > 0]
    anomaly_count = int((eligible[profit_column].abs() > eligible[sales_column]).sum())
    checked_count = int(len(eligible))
    if checked_count == 0:
        return {
            "available": False,
            "status": "insufficient_data",
            "reason": "No matched rows with positive Sales are available to validate Profit against Sales; profitability interpretation is insufficiently validated.",
            "checked_row_count": 0,
            "anomaly_row_count": 0,
            "rule": "For positive Sales, flag rows where absolute Profit exceeds Sales (absolute margin above 100%)."
        }
    return {
        "available": True,
        "status": "unreliable" if anomaly_count else "validated",
        "reason": (
            f"Profitability interpretation is unreliable: {anomaly_count:,} of {checked_count:,} positive-Sales rows have absolute Profit above Sales, implying an absolute margin above 100%. "
            "The cause cannot be determined from these fields alone."
            if anomaly_count else
            "No matched positive-Sales rows exceeded the 100% absolute-margin review rule. This check alone does not validate all source values or units."
        ),
        "checked_row_count": checked_count,
        "anomaly_row_count": anomaly_count,
        "rule": "For positive Sales, flag rows where absolute Profit exceeds Sales (absolute margin above 100%)."
    }


def find_order_identifier_columns(profile):
    return find_columns_by_keywords(
        (
            profile.get("meaningful_categorical_columns", [])
            + profile.get("identifier_columns", [])
        ),
        ORDER_IDENTIFIER_KEYWORDS
    )


def build_order_metrics(profile, df):
    columns = find_order_identifier_columns(profile)
    distinct_counts = {}

    for column in columns:
        if df is not None and column in df.columns:
            series = df[column].dropna()
            if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
                series = series.astype("string").str.strip()
                series = series[series.ne("")]
            distinct_counts[column] = int(series.nunique())

    return {
        "available": bool(columns),
        "columns": columns,
        "distinct_counts": distinct_counts
    }


def build_customer_metrics(profile, df):
    columns = find_columns_by_keywords(
        (
            profile.get("meaningful_categorical_columns", [])
            + profile.get("identifier_columns", [])
        ),
        ["customer", "client", "consumer"]
    )
    unique_counts = {}

    for column in columns:
        if df is not None and column in df.columns:
            series = df[column].dropna()
            if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
                series = series.astype("string").str.strip()
                series = series[series.ne("")]
            unique_counts[column] = int(series.nunique())

    return {
        "available": bool(columns),
        "columns": columns,
        "unique_counts": unique_counts
    }


def build_data_quality_metrics(profile):
    return {
        "null_count": int(profile.get("null_count", 0)),
        "null_percentage": float(profile.get("null_percentage", 0)),
        "duplicate_count": int(profile.get("duplicate_count", 0))
    }


def build_business_metrics(profile, df):
    semantic_selection = build_semantic_selection(profile, df)
    profit_candidates = find_monetary_profit_columns(profile)
    sales_candidates = find_sales_columns(profile, excluded_columns=profit_candidates)
    selected_profit = semantic_selection["metrics"]["profitability"]["column"]
    selected_sales = semantic_selection["metrics"]["sales"]["column"]
    # Keep candidate totals for audit/debug views, but downstream consumers use
    # the single canonical selection recorded here.
    sales = build_column_metric_group(df, sales_candidates, selected_sales)
    profitability = build_column_metric_group(df, profit_candidates, selected_profit)
    selected_order = semantic_selection["identifiers"]["orders"]["column"]
    selected_customer = semantic_selection["identifiers"]["customers"]["column"]
    order_metrics = build_order_metrics(profile, df)
    customer_metrics = build_customer_metrics(profile, df)
    order_metrics["selected_column"] = selected_order
    customer_metrics["selected_column"] = selected_customer
    order_metrics["columns"] = [selected_order] if selected_order else []
    order_metrics["available"] = bool(selected_order)
    order_metrics["distinct_counts"] = (
        {selected_order: order_metrics["distinct_counts"].get(selected_order, 0)}
        if selected_order else {}
    )
    customer_metrics["columns"] = [selected_customer] if selected_customer else []
    customer_metrics["available"] = bool(selected_customer)
    customer_metrics["unique_counts"] = (
        {selected_customer: customer_metrics["unique_counts"].get(selected_customer, 0)}
        if selected_customer else {}
    )

    return {
        "sales": sales,
        "profitability": profitability,
        "semantic_selection": semantic_selection,
        "margin": build_derived_margin(sales, profitability, df),
        "profitability_reliability": assess_profitability_reliability(
            df, selected_sales, selected_profit
        ),
        "orders": order_metrics,
        "customers": customer_metrics,
        "data_quality": build_data_quality_metrics(profile)
    }
