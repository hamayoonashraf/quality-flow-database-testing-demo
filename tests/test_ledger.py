import csv
import queue
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from ledger import (
    AccountNotFoundError,
    DuplicateIdempotencyKeyError,
    InsufficientFundsError,
    InvalidTransferError,
    create_account,
    get_account_balance,
    initialize_ledger_database,
    transfer,
)


DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "transfers.csv"
FIELDS = [
    "row_id",
    "kind",
    "account_id",
    "opening_balance",
    "source_account_id",
    "destination_account_id",
    "amount",
    "idempotency_key",
]


class InjectedTransferFailure(Exception):
    pass


def load_rows():
    rows = {}
    with DATA_PATH.open(encoding="utf-8", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        if reader.fieldnames != FIELDS:
            raise ValueError(f"{DATA_PATH}: expected columns {FIELDS}")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(
                    f"{DATA_PATH}: malformed row at line {reader.line_num}"
                )
            row_id = row["row_id"]
            if not row_id or row_id in rows:
                raise ValueError(f"{DATA_PATH}: empty or duplicate row ID {row_id!r}")
            rows[row_id] = row
    return rows


def whole_number(value, row_id):
    try:
        return int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Invalid whole number in CSV row {row_id!r}") from error


class LedgerDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load_rows()

    def setUp(self):
        self.connection = self.new_memory_database()
        self.addCleanup(self.connection.close)

    def row(self, row_id):
        try:
            return self.rows[row_id]
        except KeyError as error:
            raise ValueError(f"Missing CSV row {row_id!r} in {DATA_PATH}") from error

    def accounts(self):
        return [row for row in self.rows.values() if row["kind"] == "account"]

    def new_memory_database(self):
        connection = sqlite3.connect(":memory:")
        initialize_ledger_database(connection)
        for row in self.accounts():
            create_account(
                connection,
                row["account_id"],
                whole_number(row["opening_balance"], row["row_id"]),
            )
        connection.commit()
        return connection

    def transfer_row(self, row_id, connection=None):
        row = self.row(row_id)
        target = self.connection if connection is None else connection
        return transfer(
            target,
            row["source_account_id"],
            row["destination_account_id"],
            whole_number(row["amount"], row_id),
            row["idempotency_key"],
        )

    def snapshot(self, connection=None):
        connection = self.connection if connection is None else connection
        account_ids = [
            row["account_id"] for row in self.accounts()
        ]
        balances = tuple(
            (account_id, get_account_balance(connection, account_id))
            for account_id in account_ids
        )
        transfers = connection.execute(
            """
            SELECT transfer_id, idempotency_key, source_account_id,
                   destination_account_id, amount, status
            FROM transfers ORDER BY transfer_id
            """
        ).fetchall()
        entries = connection.execute(
            """
            SELECT transfer_id, account_id, signed_amount
            FROM ledger_entries ORDER BY entry_id
            """
        ).fetchall()
        total = connection.execute(
            "SELECT COALESCE(SUM(signed_amount), 0) FROM ledger_entries"
        ).fetchone()[0]
        return balances, transfers, entries, total

    def assert_account_balances_match_entries(self, connection=None):
        connection = self.connection if connection is None else connection
        for row in self.accounts():
            entry_total = connection.execute(
                "SELECT COALESCE(SUM(signed_amount), 0) FROM ledger_entries WHERE account_id = ?",
                (row["account_id"],),
            ).fetchone()[0]
            self.assertEqual(
                get_account_balance(connection, row["account_id"]),
                whole_number(row["opening_balance"], row["row_id"]) + entry_total,
            )

    # 1. What: complete a transfer. Why: verify double entry. Expected: balances conserve value.
    def test_completed_transfer_has_balanced_entries(self):
        row = self.row("success")
        transfer_id = self.transfer_row("success")
        record = self.connection.execute(
            """
            SELECT idempotency_key, source_account_id, destination_account_id,
                   amount, status
            FROM transfers WHERE transfer_id = ?
            """,
            (transfer_id,),
        ).fetchone()
        self.assertEqual(
            record,
            (
                row["idempotency_key"],
                row["source_account_id"],
                row["destination_account_id"],
                whole_number(row["amount"], row["row_id"]),
                "Completed",
            ),
        )
        entries = self.connection.execute(
            """
            SELECT account_id, signed_amount FROM ledger_entries
            WHERE transfer_id = ? ORDER BY signed_amount
            """,
            (transfer_id,),
        ).fetchall()
        self.assertEqual(
            entries,
            [
                (row["source_account_id"], -40),
                (row["destination_account_id"], 40),
            ],
        )
        self.assertEqual(len(entries), 2)
        self.assertEqual(sum(amount for _, amount in entries), 0)
        self.assertEqual(
            self.connection.execute(
                "SELECT SUM(signed_amount) FROM ledger_entries"
            ).fetchone()[0],
            0,
        )
        self.assertEqual(get_account_balance(self.connection, "ACC-001"), 60)
        self.assertEqual(get_account_balance(self.connection, "ACC-002"), 40)
        self.assert_account_balances_match_entries()

    # 2. What: validate requests and balance limits. Why: reject unsafe transfers. Expected: no partial writes.
    def test_input_and_balance_rules(self):
        invalid = (
            ("empty-source", InvalidTransferError),
            ("empty-destination", InvalidTransferError),
            ("unknown-account", AccountNotFoundError),
            ("self-transfer", InvalidTransferError),
            ("amount-zero", InvalidTransferError),
            ("amount-negative", InvalidTransferError),
            ("amount-decimal", InvalidTransferError),
            ("amount-nonnumeric", InvalidTransferError),
            ("amount-empty", InvalidTransferError),
            ("amount-missing", InvalidTransferError),
            ("key-missing", InvalidTransferError),
            ("key-empty", InvalidTransferError),
            ("source-missing", InvalidTransferError),
            ("destination-missing", InvalidTransferError),
        )
        for row_id, expected_error in invalid:
            row = self.row(row_id)
            before = self.snapshot()
            with self.subTest(row_id=row_id):
                amount = row["amount"]
                if row_id == "amount-decimal":
                    amount = float(amount)
                elif row_id in ("amount-zero", "amount-negative"):
                    amount = int(amount)
                elif row_id == "amount-missing":
                    amount = None
                elif row_id not in ("amount-nonnumeric", "amount-empty"):
                    amount = int(amount)
                source_account_id = row["source_account_id"]
                destination_account_id = row["destination_account_id"]
                idempotency_key = row["idempotency_key"]
                if row_id == "source-missing":
                    source_account_id = None
                elif row_id == "destination-missing":
                    destination_account_id = None
                elif row_id == "key-missing":
                    idempotency_key = None
                with self.assertRaises(expected_error):
                    transfer(
                        self.connection,
                        source_account_id,
                        destination_account_id,
                        amount,
                        idempotency_key,
                    )
                self.assertEqual(self.snapshot(), before)

        account_count = self.connection.execute(
            "SELECT COUNT(*) FROM accounts"
        ).fetchone()[0]
        for row_id in (
            "account-empty",
            "opening-negative",
            "opening-decimal",
            "opening-nonnumeric",
        ):
            invalid_account = self.row(row_id)
            opening_balance = invalid_account["opening_balance"]
            if row_id == "opening-decimal":
                opening_balance = float(opening_balance)
            elif row_id == "opening-negative":
                opening_balance = int(opening_balance)
            with self.subTest(row_id=row_id):
                with self.assertRaises(InvalidTransferError):
                    create_account(
                        self.connection,
                        invalid_account["account_id"],
                        opening_balance,
                    )
                self.assertEqual(
                    self.connection.execute(
                        "SELECT COUNT(*) FROM accounts"
                    ).fetchone()[0],
                    account_count,
                )
        duplicate_account = self.row("account-duplicate")
        with self.assertRaises(sqlite3.IntegrityError):
            create_account(
                self.connection,
                duplicate_account["account_id"],
                whole_number(
                    duplicate_account["opening_balance"], duplicate_account["row_id"]
                ),
            )
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM accounts").fetchone()[0],
            account_count,
        )
        self.assertEqual(get_account_balance(self.connection, "ACC-001"), 100)
        self.assertEqual(get_account_balance(self.connection, "acc-001"), 5)

        connection = self.new_memory_database()
        try:
            before = self.snapshot(connection)
            insufficient = self.row("insufficient")
            with self.assertRaises(InsufficientFundsError):
                self.transfer_row("insufficient", connection)
            self.assertEqual(self.snapshot(connection), before)
            corrected_id = transfer(
                connection,
                insufficient["source_account_id"],
                insufficient["destination_account_id"],
                70,
                insufficient["idempotency_key"],
            )
            self.assertIsNotNone(corrected_id)
            self.assertEqual(get_account_balance(connection, "ACC-001"), 30)
            self.assertEqual(get_account_balance(connection, "ACC-002"), 70)
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM transfers WHERE idempotency_key = ?",
                    (insufficient["idempotency_key"],),
                ).fetchone()[0],
                1,
            )
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM ledger_entries").fetchone()[0],
                2,
            )
        finally:
            connection.close()

        exact_connection = self.new_memory_database()
        try:
            self.transfer_row("exact-balance", exact_connection)
            self.assertEqual(get_account_balance(exact_connection, "ACC-001"), 0)
        finally:
            exact_connection.close()
        zero_connection = self.new_memory_database()
        try:
            before = self.snapshot(zero_connection)
            with self.assertRaises(InsufficientFundsError):
                self.transfer_row("zero-balance", zero_connection)
            self.assertEqual(self.snapshot(zero_connection), before)
        finally:
            zero_connection.close()

    # 3. What: fail between debit and credit. Why: verify atomicity. Expected: rollback and retry succeed.
    def test_mid_transfer_failure_rolls_back_then_retries(self):
        row = self.row("rollback")
        before = self.snapshot()

        def fail_after_debit():
            raise InjectedTransferFailure("Synthetic failure after debit entry")

        with self.assertRaises(InjectedTransferFailure):
            transfer(
                self.connection,
                row["source_account_id"],
                row["destination_account_id"],
                whole_number(row["amount"], row["row_id"]),
                row["idempotency_key"],
                failure_hook=fail_after_debit,
            )
        self.assertEqual(self.snapshot(), before)

        transfer_id = self.transfer_row("rollback")
        self.assertIsNotNone(transfer_id)
        self.assertEqual(len(self.snapshot()[1]), 1)
        self.assertEqual(len(self.snapshot()[2]), 2)
        self.assertEqual(get_account_balance(self.connection, "ACC-001"), 75)
        self.assertEqual(get_account_balance(self.connection, "ACC-002"), 25)

    # 4. What: reuse completed keys. Why: enforce idempotency. Expected: reject without changing the original.
    def test_completed_idempotency_key_cannot_be_reused(self):
        self.transfer_row("duplicate-first")
        before = self.snapshot()
        for row_id in ("duplicate-same", "duplicate-changed"):
            row = self.row(row_id)
            with self.subTest(row_id=row_id):
                with self.assertRaises(DuplicateIdempotencyKeyError):
                    self.transfer_row(row_id)
                self.assertEqual(self.snapshot(), before)

        self.transfer_row("case-key-upper")
        self.transfer_row("case-key-lower")
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM transfers WHERE idempotency_key IN (?, ?)",
                ("KEY-CASE", "key-case"),
            ).fetchone()[0],
            2,
        )

    # 5. What: race two transfers against one balance. Why: prevent double spend. Expected: one completes.
    def test_parallel_transfers_allow_only_one_spend(self):
        for run_number in range(20):
            with self.subTest(run=run_number + 1):
                with tempfile.TemporaryDirectory() as directory:
                    database_path = Path(directory) / "ledger.sqlite3"
                    setup = sqlite3.connect(database_path)
                    initialize_ledger_database(setup)
                    for row in self.accounts():
                        create_account(
                            setup,
                            row["account_id"],
                            whole_number(row["opening_balance"], row["row_id"]),
                        )
                    setup.commit()
                    setup.close()

                    barrier = threading.Barrier(3)
                    outcomes = queue.Queue()

                    def submit(row_id):
                        row = self.row(row_id)
                        connection = sqlite3.connect(database_path, timeout=10)
                        connection.execute("PRAGMA foreign_keys = ON")
                        connection.execute("PRAGMA busy_timeout = 10000")
                        try:
                            barrier.wait(timeout=10)
                            transfer_id = transfer(
                                connection,
                                row["source_account_id"],
                                row["destination_account_id"],
                                whole_number(row["amount"], row_id),
                                row["idempotency_key"],
                            )
                            outcomes.put(("completed", transfer_id, row_id))
                        except InsufficientFundsError:
                            outcomes.put(("insufficient", None, row_id))
                        except Exception as error:
                            outcomes.put(("error", error, row_id))
                        finally:
                            connection.close()

                    threads = [
                        threading.Thread(target=submit, args=(row_id,))
                        for row_id in ("parallel-a", "parallel-b")
                    ]
                    for thread in threads:
                        thread.start()
                    barrier.wait(timeout=10)
                    for thread in threads:
                        thread.join(timeout=15)
                        self.assertFalse(thread.is_alive(), "Transfer thread did not finish")
                    results = [outcomes.get(timeout=2), outcomes.get(timeout=2)]
                    errors = [result for result in results if result[0] == "error"]
                    self.assertEqual(errors, [])
                    self.assertEqual(
                        sorted(result[0] for result in results),
                        ["completed", "insufficient"],
                    )

                    connection = sqlite3.connect(database_path)
                    connection.execute("PRAGMA foreign_keys = ON")
                    try:
                        self.assertEqual(
                            get_account_balance(connection, "ACC-001"), 30
                        )
                        self.assertEqual(
                            get_account_balance(connection, "ACC-002"), 70
                        )
                        self.assertEqual(
                            connection.execute(
                                "SELECT COUNT(*) FROM transfers"
                            ).fetchone()[0],
                            1,
                        )
                        self.assertEqual(
                            connection.execute(
                                "SELECT COUNT(*) FROM ledger_entries"
                            ).fetchone()[0],
                            2,
                        )
                        self.assertEqual(
                            connection.execute(
                                "SELECT SUM(signed_amount) FROM ledger_entries"
                            ).fetchone()[0],
                            0,
                        )
                        rejected_id = next(
                            result[2]
                            for result in results
                            if result[0] == "insufficient"
                        )
                        rejected_key = self.row(rejected_id)["idempotency_key"]
                        self.assertIsNone(
                            connection.execute(
                                "SELECT 1 FROM transfers WHERE idempotency_key = ?",
                                (rejected_key,),
                            ).fetchone()
                        )
                        self.assert_account_balances_match_entries(connection)
                    finally:
                        connection.close()


if __name__ == "__main__":
    unittest.main()
