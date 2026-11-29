import math
import pandas as pd
import plotly.express as px


def aggregate_metric_by_category(df, category_column, metric_column, max_categories=12):
    if (
        df is None
        or category_column not in df.columns
        or metric_column not in df.columns
    ):
        return df

    grouped = (
        df[[category_column, metric_column]]
        .replace([float("inf"), float("-inf")], pd.NA)
        .dropna()
        .groupby(category_column, dropna=True)[metric_column]
        .sum()
        .sort_values(ascending=False)
    )
    if len(grouped) > max_categories:
        # Keep every negative category visible. Group only the non-negative tail,
        # so losses cannot disappear inside a positive remainder.
        original_category_labels = {str(value) for value in grouped.index}
        negative = grouped[grouped < 0]
        non_negative = grouped[grouped >= 0]
        positive_slots = max(1, max_categories - 1)
        top = non_negative.head(positive_slots)
        remainder_values = non_negative.iloc[positive_slots:]
        grouped = pd.concat([top, negative])
        if not remainder_values.empty:
            remainder_label = "Other categories"
            suffix = 1
            while remainder_label in original_category_labels:
                remainder_label = (
                    "Other categories (grouped)"
                    if suffix == 1 else f"Other categories (grouped {suffix})"
                )
                suffix += 1
            grouped = pd.concat([
                grouped,
                pd.Series({remainder_label: remainder_values.sum()})
            ])
        grouped = grouped.sort_values(ascending=False, kind="stable")
    if not all(math.isfinite(float(value)) for value in grouped):
        return pd.DataFrame(columns=[category_column, metric_column])
    return grouped.rename_axis(category_column).reset_index(name=metric_column)


def aggregate_metric_by_date(df, date_column, metric_column):
    if (
        df is None
        or date_column not in df.columns
        or metric_column not in df.columns
    ):
        return df

    chart_df = df[[date_column, metric_column]].copy()
    chart_df = chart_df.replace([float("inf"), float("-inf")], pd.NA)
    chart_df[date_column] = pd.to_datetime(
        chart_df[date_column],
        errors="coerce"
    )
    chart_df = chart_df.dropna()

    valid_dates = chart_df[date_column].dropna()
    if valid_dates.empty:
        return chart_df.iloc[0:0]
    if (valid_dates.max() - valid_dates.min()).days > 90:
        chart_df[date_column] = chart_df[date_column].dt.to_period("M").dt.to_timestamp()
    grouped = (chart_df.groupby(date_column, dropna=True)[metric_column]
               .sum().reset_index().sort_values(date_column))
    if not all(math.isfinite(float(value)) for value in grouped[metric_column]):
        return chart_df.iloc[0:0]
    return grouped


def create_line_chart(df, x_col, y_col):

    fig = px.line(
        df,
        x=x_col,
        y=y_col,
        title=f"{y_col} over {x_col}"
    )

    return fig

def create_bar_chart(df, x_col, y_col):

    fig = px.bar(
        df,
        x=x_col,
        y=y_col,
        title=f"{y_col} by {x_col}",
        orientation="h"
    )
    fig.update_layout(yaxis={"categoryorder": "total ascending"}, xaxis_title=y_col, yaxis_title="")

    return fig


def create_scatter_chart(df, x_col, y_col):
    chart_df = df[[x_col, y_col]].replace([float("inf"), float("-inf")], pd.NA).dropna().copy()
    aggregated = False
    if len(chart_df) > 750:
        aggregated = True
        numeric_x = pd.to_numeric(chart_df[x_col], errors="coerce")
        valid = numeric_x.notna()
        chart_df = chart_df.loc[valid].copy()
        numeric_x = numeric_x.loc[valid]
        if chart_df.empty:
            return px.scatter(title=f"{y_col} by {x_col}")
        if numeric_x.nunique() > 30:
            bins = min(20, max(5, int(numeric_x.nunique() ** 0.5)))
            bin_values = pd.qcut(numeric_x, q=bins, duplicates="drop")
            chart_df["_x_bin"] = bin_values
            chart_df["_x_center"] = bin_values.map(lambda interval: interval.mid).astype(float)
            summary = chart_df.groupby("_x_bin", observed=True, as_index=False).agg(
                **{
                    x_col: ("_x_center", "mean"),
                    y_col: (y_col, "mean"),
                    "_y_spread": (y_col, "std"),
                    "_point_count": (y_col, "count"),
                }
            )
        else:
            chart_df[x_col] = numeric_x
            summary = chart_df.groupby(x_col, observed=True, as_index=False).agg(
                **{
                    y_col: (y_col, "mean"),
                    "_y_spread": (y_col, "std"),
                    "_point_count": (y_col, "count"),
                }
            )
        summary["_y_spread"] = summary["_y_spread"].fillna(0)
        chart_df = summary
    title = f"{y_col} by {x_col}"
    if aggregated:
        title += " (aggregated means; points are not individual records)"
    fig = px.scatter(
        chart_df,
        x=x_col,
        y=y_col,
        title=title,
        error_y="_y_spread" if aggregated else None,
        hover_data={"_point_count": True, "_y_spread": ":.3f"} if aggregated else None
    )

    return fig


def create_histogram(df, column):
    chart_df = df[[column]].replace([float("inf"), float("-inf")], pd.NA).dropna()
    fig = px.histogram(
        chart_df,
        x=column,
        title=f"Distribuição de {column}"
    )

    return fig
