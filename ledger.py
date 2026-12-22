"""SQLite-backed synthetic account transfers and double-entry ledger."""

import sqlite3
from collections.abc import Callable


class TransferError(Exception):
    """Base error for a rejected transfer."""


class InvalidTransferError(TransferError):
    """Raised when transfer input violates a rule."""


class AccountNotFoundError(TransferError):
    """Raised when a transfer references an unknown account."""


class InsufficientFundsError(TransferError):
    """Raised when the source account cannot cover a transfer."""


class DuplicateIdempotencyKeyError(TransferError):
    """Raised when a completed idempotency key is reused."""


def initialize_ledger_database(connection: sqlite3.Connection) -> None:
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS accounts (
            account_id TEXT NOT NULL PRIMARY KEY COLLATE BINARY
                CHECK (length(account_id) > 0),
            opening_balance INTEGER NOT NULL
                CHECK (typeof(opening_balance) = 'integer' AND opening_balance >= 0)
        );
        CREATE TABLE IF NOT EXISTS transfers (
            transfer_id INTEGER PRIMARY KEY,
            idempotency_key TEXT NOT NULL UNIQUE COLLATE BINARY
                CHECK (length(idempotency_key) > 0),
            source_account_id TEXT NOT NULL REFERENCES accounts(account_id),
            destination_account_id TEXT NOT NULL REFERENCES accounts(account_id),
            amount INTEGER NOT NULL
                CHECK (typeof(amount) = 'integer' AND amount > 0),
            status TEXT NOT NULL CHECK (status = 'Completed'),
            CHECK (source_account_id <> destination_account_id)
        );
        CREATE TABLE IF NOT EXISTS ledger_entries (
            entry_id INTEGER PRIMARY KEY,
            transfer_id INTEGER NOT NULL REFERENCES transfers(transfer_id),
            account_id TEXT NOT NULL REFERENCES accounts(account_id),
            signed_amount INTEGER NOT NULL
                CHECK (typeof(signed_amount) = 'integer' AND signed_amount <> 0)
        );
        """
    )


def create_account(
    connection: sqlite3.Connection, account_id: str, opening_balance: int
) -> None:
    if not isinstance(account_id, str) or not account_id:
        raise InvalidTransferError("Account ID must be nonempty text")
    if (
        isinstance(opening_balance, bool)
        or not isinstance(opening_balance, int)
        or opening_balance < 0
    ):
        raise InvalidTransferError("Opening balance must be a nonnegative whole number")
    connection.execute(
        "INSERT INTO accounts (account_id, opening_balance) VALUES (?, ?)",
        (account_id, opening_balance),
    )


def get_account_balance(connection: sqlite3.Connection, account_id: str) -> int:
    row = connection.execute(
        """
        SELECT accounts.opening_balance + COALESCE(SUM(ledger_entries.signed_amount), 0)
        FROM accounts
        LEFT JOIN ledger_entries USING (account_id)
        WHERE accounts.account_id = ?
        GROUP BY accounts.account_id
        """,
        (account_id,),
    ).fetchone()
    if row is None:
        raise AccountNotFoundError(f"Unknown account: {account_id!r}")
    return row[0]


def transfer(
    connection: sqlite3.Connection,
    source_account_id: str,
    destination_account_id: str,
    amount: int,
    idempotency_key: str,
    failure_hook: Callable[[], None] | None = None,
) -> int:
    if (
        not isinstance(source_account_id, str)
        or not source_account_id
        or not isinstance(destination_account_id, str)
        or not destination_account_id
    ):
        raise InvalidTransferError("Source and destination IDs must be nonempty text")
    if source_account_id == destination_account_id:
        raise InvalidTransferError("Source and destination accounts must differ")
    if not isinstance(idempotency_key, str) or not idempotency_key:
        raise InvalidTransferError("Idempotency key must be nonempty text")
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise InvalidTransferError("Transfer amount must be a positive whole number")
    if failure_hook is not None and not callable(failure_hook):
        raise InvalidTransferError("Failure hook must be callable")
    if connection.in_transaction:
        raise RuntimeError("Transfer requires a connection with no active transaction")

    try:
        connection.execute("BEGIN IMMEDIATE")
        for account_id in (source_account_id, destination_account_id):
            exists = connection.execute(
                "SELECT 1 FROM accounts WHERE account_id = ?", (account_id,)
            ).fetchone()
            if exists is None:
                raise AccountNotFoundError(f"Unknown account: {account_id!r}")
        duplicate = connection.execute(
            "SELECT 1 FROM transfers WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        if duplicate is not None:
            raise DuplicateIdempotencyKeyError(
                f"Completed idempotency key already exists: {idempotency_key!r}"
            )
        if get_account_balance(connection, source_account_id) < amount:
            raise InsufficientFundsError(
                f"Account {source_account_id!r} has insufficient funds"
            )

        cursor = connection.execute(
            """
            INSERT INTO transfers (
                idempotency_key, source_account_id, destination_account_id,
                amount, status
            ) VALUES (?, ?, ?, ?, 'Completed')
            """,
            (
                idempotency_key,
                source_account_id,
                destination_account_id,
                amount,
            ),
        )
        transfer_id = cursor.lastrowid
        if transfer_id is None:
            raise RuntimeError("SQLite did not return the transfer ID")
        connection.execute(
            """
            INSERT INTO ledger_entries (transfer_id, account_id, signed_amount)
            VALUES (?, ?, ?)
            """,
            (transfer_id, source_account_id, -amount),
        )
        if failure_hook is not None:
            failure_hook()
        connection.execute(
            """
            INSERT INTO ledger_entries (transfer_id, account_id, signed_amount)
            VALUES (?, ?, ?)
            """,
            (transfer_id, destination_account_id, amount),
        )
        connection.commit()
        return transfer_id
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
