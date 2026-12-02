
SCHEMA = {
    "schema": "analytics",
    "view": "vw_monthly_sales",

    "description": (
        "Monthly sales analytics view containing "
        "product-wise and customer-wise sales."
    ),

    "grain": [
        "year",
        "month",
        "product_name",
        "customer_name"
    ],

    "columns": {
        "year": "Integer sales year",
        "month": "Integer sales month",
        "month_name": "Month name",
        "product_name": "Product name",
        "customer_name": "Customer name",
        "total_quantity": "Total quantity sold",
        "total_revenue": "Total sales revenue"
    },

    "metrics": {
        "sales_revenue": "SUM(total_revenue)",
        "sales_quantity": "SUM(total_quantity)"
    },

    "rules": [
        "Use only analytics.vw_monthly_sales.",
        "Use total_revenue for sales revenue.",
        "Use total_quantity for sales quantity.",
        "Use year and month for date filtering.",
        "Do not sum across duplicate underlying records.",
        "Do not invent columns."
    ]
}
