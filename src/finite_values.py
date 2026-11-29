"""Shared cleaning for deterministic analyses that require finite numbers."""

import pandas as pd


def finite_numeric_rows(df, dimension_columns, numeric_columns):
    columns = list(dict.fromkeys([*dimension_columns, *numeric_columns]))
    if df is None or not columns or any(column not in df.columns for column in columns):
        return pd.DataFrame(columns=columns)

    clean = df[columns].copy()
    for column in numeric_columns:
        clean[column] = pd.to_numeric(clean[column], errors="coerce")
        clean[column] = clean[column].replace([float("inf"), float("-inf")], pd.NA)
    return clean.dropna(subset=columns)
