BUSINESS_AREA_KEYWORDS = {
    "Sales": [
        "sales",
        "sale",
        "revenue",
        "order",
        "invoice",
        "transaction"
    ],
    "Customers": [
        "customer",
        "client",
        "segment",
        "consumer"
    ],
    "Products": [
        "product",
        "item",
        "sku",
        "category",
        "subcategory"
    ],
    "Finance": [
        "profit",
        "margin",
        "cost",
        "discount",
        "price",
        "amount"
    ],
    "Geography": [
        "region",
        "country",
        "city",
        "state",
        "market",
        "territory"
    ],
    "Operations": [
        "ship",
        "delivery",
        "quantity",
        "stock",
        "inventory",
        "status"
    ]
}

METRIC_KEYWORDS = [
    "sales",
    "revenue",
    "profit",
    "margin",
    "cost",
    "price",
    "amount",
    "quantity",
    "discount",
    "tax",
    "total",
    "value"
]

# Monetary metric keyword families used by the deterministic metric pipeline.
SALES_METRIC_KEYWORDS = [
    "sales",
    "sale",
    "revenue",
    "amount"
]

PROFITABILITY_METRIC_KEYWORDS = [
    "profit",
    "margin"
]

# Name markers that indicate a ratio / rate / percentage field rather than a
# monetary total. A column carrying any of these markers must never be summed
# as total Revenue or total Profit.
PROFIT_RATE_INDICATOR_KEYWORDS = [
    "margin",
    "rate",
    "percentage",
    "ratio",
    "%",
    "profitability",
    "percent",
    "pct"
]


def normalize_column_name(column_name):
    return str(column_name).lower().replace("_", " ").replace("-", " ").strip()


def column_matches_keywords(column_name, keywords):
    normalized_name = normalize_column_name(column_name)

    return any(keyword in normalized_name for keyword in keywords)


def is_rate_like_column(column_name):
    normalized_name = normalize_column_name(column_name)

    return any(
        marker in normalized_name
        for marker in PROFIT_RATE_INDICATOR_KEYWORDS
    )


def is_monetary_profit_column(column_name):
    normalized_name = normalize_column_name(column_name)

    if "profit" not in normalized_name:
        return False

    if "profitab" in normalized_name:
        return False

    if any(marker in normalized_name for marker in ("score", "index", "points", "count", "pct", "average", "avg", " per ")):
        return False

    return not is_rate_like_column(normalized_name)


BUSINESS_CONCEPT_KEYWORDS = {
    "metrics": {
        "sales": [
            "sales",
            "sale",
            "revenue",
            "amount"
        ],
        "profitability": [
            "profit",
            "margin"
        ],
        "discount": [
            "discount"
        ],
        "quantity": [
            "quantity",
            "units"
        ]
    },
    "dimensions": {
        "time": [
            "date",
            "data",
            "time",
            "timestamp",
            "datetime"
        ],
        "geography": [
            "region",
            "country",
            "city",
            "state",
            "market",
            "territory"
        ],
        "customer": [
            "customer",
            "client",
            "consumer"
        ],
        "customer_segment": [
            "segment",
            "customer segment",
            "client segment"
        ],
        "product": [
            "product",
            "item",
            "sku"
        ],
        "product_category": [
            "category",
            "subcategory",
            "sub category"
        ],
        "operations": [
            "ship",
            "delivery",
            "status",
            "stock",
            "inventory"
        ]
    }
}
