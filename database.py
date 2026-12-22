"""SQLite operations for the synthetic product demo."""

import sqlite3


def initialize_database(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY,
            sku TEXT NOT NULL UNIQUE
                CHECK (length(trim(sku, char(9) || char(10) || char(11) ||
                    char(12) || char(13) || ' ')) > 0),
            name TEXT NOT NULL
                CHECK (length(trim(name, char(9) || char(10) || char(11) ||
                    char(12) || char(13) || ' ')) > 0),
            quantity INTEGER NOT NULL
                CHECK (typeof(quantity) = 'integer' AND quantity >= 0)
        )
        """
    )


def add_product(
    connection: sqlite3.Connection, sku: str, name: str, quantity: int
) -> int:
    cursor = connection.execute(
        "INSERT INTO products (sku, name, quantity) VALUES (?, ?, ?)",
        (sku, name, quantity),
    )
    if cursor.lastrowid is None:
        raise RuntimeError("SQLite did not return the inserted product ID")
    return cursor.lastrowid


def update_product(
    connection: sqlite3.Connection, product_id: int, name: str, quantity: int
) -> int:
    cursor = connection.execute(
        "UPDATE products SET name = ?, quantity = ? WHERE id = ?",
        (name, quantity, product_id),
    )
    return cursor.rowcount


def get_product_by_sku(
    connection: sqlite3.Connection, sku: str
) -> tuple[int, str, str, int] | None:
    cursor = connection.execute(
        "SELECT id, sku, name, quantity FROM products WHERE sku = ?", (sku,)
    )
    return cursor.fetchone()
