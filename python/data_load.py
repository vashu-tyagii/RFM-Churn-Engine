from pathlib import Path
from urllib.parse import quote_plus
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.exc import SQLAlchemyError

# --- Config ---
DB_USER = "root"
DB_PASS = quote_plus("Vashu@MYSQL")
DB_HOST = "127.0.0.1"
DB_PORT = 3306
DB_NAME = "rfm_db"

# Always resolve project root regardless of current working directory
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

ENGINE_URL = f"mysql+pymysql://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
engine = create_engine(ENGINE_URL, pool_pre_ping=True)

# Exact FK dependency order with Olist filenames
LOAD_ORDER = [
    ("product_category_name_translation.csv", "product_category_name_translation", []),
    ("olist_geolocation_dataset.csv", "geolocation", []),
    ("olist_products_dataset.csv", "products", []),
    ("olist_sellers_dataset.csv", "sellers", []),
    ("olist_customers_dataset.csv", "customers", []),
    (
        "olist_orders_dataset.csv",
        "orders",
        [
            "order_purchase_timestamp",
            "order_approved_at",
            "order_delivered_carrier_date",
            "order_delivered_customer_date",
            "order_estimated_delivery_date",
        ],
    ),
    ("olist_order_items_dataset.csv", "order_items", ["shipping_limit_date"]),
    ("olist_order_payments_dataset.csv", "order_payments", []),
    (
        "olist_order_reviews_dataset.csv",
        "order_reviews",
        ["review_creation_date", "review_answer_timestamp"],
    ),
]

INT_COLS_BY_TABLE = {
    "products": [
        "product_name_lenght",
        "product_description_lenght",
        "product_photos_qty",
    ],
    "order_items": ["order_item_id"],
    "order_payments": ["payment_sequential", "payment_installments"],
    "order_reviews": ["review_score"],
}


def insert_ignore_chunk(table, conn, keys, data_iter):
    rows = [dict(zip(keys, row)) for row in data_iter]
    if not rows:
        return 0
    stmt = insert(table.table).prefix_with("IGNORE").values(rows)
    result = conn.execute(stmt)
    return result.rowcount


def load_table(csv_name: str, table_name: str, date_cols: list[str]) -> None:
    csv_path = DATA_DIR / csv_name
    if not csv_path.exists():
        raise FileNotFoundError(f"Missing CSV: {csv_path}")

    df = pd.read_csv(csv_path, encoding="utf-8-sig")

    # Strip accidental leading/trailing whitespace on string columns
    for col in df.select_dtypes(include="object").columns:
        df[col] = df[col].map(lambda x: x.strip() if isinstance(x, str) else x)

    for col in date_cols:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")

    for col in INT_COLS_BY_TABLE.get(table_name, []):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")

    # Convert pandas NA/NaN/NaT to Python None so SQLAlchemy inserts SQL NULL
    df = df.astype(object).where(pd.notna(df), None)

    df.to_sql(
        name=table_name,
        con=engine,
        if_exists="append",
        index=False,
        chunksize=500,
        method=insert_ignore_chunk,
    )
    print(f"[OK] Processed {len(df)} rows into '{table_name}' from '{csv_name}'")


def main() -> None:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))

        for csv_name, table_name, date_cols in LOAD_ORDER:
            load_table(csv_name, table_name, date_cols)

    except SQLAlchemyError as e:
        print("\n--- EXACT DB ERROR ---")
        print("orig:", repr(e.orig))
        raise


if __name__ == "__main__":
    main()