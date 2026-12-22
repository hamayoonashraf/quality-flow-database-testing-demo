import csv
import sqlite3
import unittest
from pathlib import Path

from database import add_product, get_product_by_sku, initialize_database, update_product


DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "products.csv"
FIELDS = ["row_id", "sku", "name", "quantity"]


def load_rows():
    rows = {}
    with DATA_PATH.open(encoding="utf-8", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        if reader.fieldnames != FIELDS:
            raise ValueError(f"{DATA_PATH}: expected columns {FIELDS}")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"{DATA_PATH}: malformed row at line {reader.line_num}")
            row_id = row["row_id"]
            if not row_id or row_id in rows:
                raise ValueError(f"{DATA_PATH}: empty or duplicate row ID {row_id!r}")
            rows[row_id] = row
    return rows


def quantity(row):
    try:
        return int(row["quantity"])
    except ValueError as error:
        raise ValueError(f"Invalid quantity in CSV row {row['row_id']!r}") from error


class ProductDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load_rows()

    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.addCleanup(self.connection.close)
        initialize_database(self.connection)

    def row(self, row_id):
        try:
            return self.rows[row_id]
        except KeyError as error:
            raise ValueError(f"Missing CSV row {row_id!r} in {DATA_PATH}") from error

    # 1. What: insert a product. Why: verify storage. Expected: fields match.
    def test_insert_product(self):
        row = self.row("insert")
        product_id = add_product(
            self.connection, row["sku"], row["name"], quantity(row)
        )
        self.assertEqual(
            get_product_by_sku(self.connection, row["sku"]),
            (product_id, row["sku"], row["name"], quantity(row)),
        )

    # 2. What: update a product. Why: verify changes. Expected: new fields persist.
    def test_update_product(self):
        before = self.row("update-before")
        after = self.row("update-after")
        product_id = add_product(
            self.connection, before["sku"], before["name"], quantity(before)
        )
        self.assertEqual(
            update_product(self.connection, product_id, after["name"], quantity(after)),
            1,
        )
        self.assertEqual(
            get_product_by_sku(self.connection, before["sku"]),
            (product_id, before["sku"], after["name"], quantity(after)),
        )

    # 3. What: query SKUs. Why: distinguish matches. Expected: product or None.
    def test_query_product(self):
        present = self.row("query-present")
        missing = self.row("query-missing")
        product_id = add_product(
            self.connection, present["sku"], present["name"], quantity(present)
        )
        self.assertEqual(
            get_product_by_sku(self.connection, present["sku"]),
            (product_id, present["sku"], present["name"], quantity(present)),
        )
        self.assertIsNone(get_product_by_sku(self.connection, missing["sku"]))

    # 4. What: insert invalid records. Why: enforce constraints. Expected: rejection.
    def test_reject_invalid_products(self):
        for row_id in (
            "invalid-name-empty",
            "invalid-name-whitespace",
            "invalid-sku-empty",
            "invalid-sku-whitespace",
            "invalid-negative",
        ):
            row = self.row(row_id)
            field = "name" if row_id == "invalid-name-whitespace" else "sku"
            values = row[field] if row_id.endswith("-whitespace") else [row[field]]
            for value in values:
                with self.subTest(row_id=row_id, value=repr(value)):
                    sku = value if field == "sku" else row["sku"]
                    name = value if field == "name" else row["name"]
                    with self.assertRaises(sqlite3.IntegrityError):
                        add_product(self.connection, sku, name, quantity(row))
                    self.assertEqual(
                        self.connection.execute("SELECT COUNT(*) FROM products").fetchone()[0],
                        0,
                    )

    # 5. What: insert a duplicate SKU. Why: protect uniqueness. Expected: rejection.
    def test_reject_duplicate_sku(self):
        original = self.row("duplicate-original")
        repeat = self.row("duplicate-repeat")
        product_id = add_product(
            self.connection, original["sku"], original["name"], quantity(original)
        )
        with self.assertRaises(sqlite3.IntegrityError):
            add_product(self.connection, repeat["sku"], repeat["name"], quantity(repeat))
        self.assertEqual(
            get_product_by_sku(self.connection, original["sku"]),
            (product_id, original["sku"], original["name"], quantity(original)),
        )
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM products").fetchone()[0], 1
        )


if __name__ == "__main__":
    unittest.main()
