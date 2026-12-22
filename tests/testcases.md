# Product database test cases

The product cases below are automated `unittest` cases using synthetic inputs
from [`data/products.csv`](../data/products.csv). They use isolated in-memory
SQLite databases. The transfer-ledger cases use
[`data/transfers.csv`](../data/transfers.csv); they use in-memory databases
except LED-05, which creates a fresh temporary file-backed database per
iteration. Python 3 and its standard-library `sqlite3`, `csv`, `unittest`,
`threading`, and `tempfile` modules are required.

## DB-01 — Insert a product

- **Purpose/category:** Verify insertion; positive.
- **Data:** CSV row `insert`: SKU `INSERT-001`, name `Synthetic insert product`,
  quantity `3`.
- **Steps:**
  1. Insert the product.
  2. Query by SKU.
- **Expected:** The returned ID and stored SKU, name, and quantity match the
  inserted values.
- **Automation:** `ProductDatabaseTests.test_insert_product` in
  [`test_database.py`](test_database.py).

## DB-02 — Update a product

- **Purpose/category:** Verify changes to a stored product; positive.
- **Data:** CSV rows `update-before` and `update-after`; the name changes from
  `Original product` to `Updated product`, and quantity from `2` to `7`.
- **Steps:**
  1. Insert the initial product.
  2. Update its name and quantity and query its original SKU.
- **Expected:** One row is updated; the original ID and SKU remain and the new
  name and quantity are returned.
- **Automation:** `ProductDatabaseTests.test_update_product` in
  [`test_database.py`](test_database.py).

## DB-03 — Query present and missing SKUs

- **Purpose/category:** Verify lookup results; positive and negative.
- **Data:** CSV row `query-present` has SKU `QUERY-001`, name
  `Synthetic query product`, and quantity `5`. Row `query-missing` has SKU
  `QUERY-MISSING` and no insertion data.
- **Steps:**
  1. Insert the present product and query its SKU.
  2. Query the missing SKU.
- **Expected:** The present product's ID and fields are returned; the missing
  SKU returns `None`.
- **Automation:** `ProductDatabaseTests.test_query_product` in
  [`test_database.py`](test_database.py).

## DB-04 — Reject invalid products

- **Purpose/category:** Verify input constraints; negative and boundary.
- **Data:** CSV rows `invalid-name-empty`, `invalid-name-whitespace`,
  `invalid-sku-empty`, `invalid-sku-whitespace`, and `invalid-negative`.
  The whitespace rows contain a space, tab, carriage return, and line feed;
  the negative quantity is `-1`.
- **Steps:**
  1. Try to insert each empty value and each individual whitespace character.
  2. Try to insert the product with negative quantity.
  3. Check the table after each attempt.
- **Expected:** Each insert raises `sqlite3.IntegrityError`; the table remains
  empty.
- **Automation:** `ProductDatabaseTests.test_reject_invalid_products` in
  [`test_database.py`](test_database.py).

## DB-05 — Reject a duplicate SKU

- **Purpose/category:** Verify SKU uniqueness; duplicate submission.
- **Data:** CSV rows `duplicate-original` and `duplicate-repeat` both use SKU
  `DUPLICATE-001`, with distinct names and quantities.
- **Steps:**
  1. Insert the original product.
  2. Attempt to insert the second product with the same SKU.
  3. Query the original and count the rows.
- **Expected:** The second insert raises `sqlite3.IntegrityError`; the original
  fields are unchanged and exactly one row exists.
- **Automation:** `ProductDatabaseTests.test_reject_duplicate_sku` in
  [`test_database.py`](test_database.py).

## LED-01 — Complete a balanced transfer

- **Purpose/category:** Verify a successful double-entry transfer; positive and
  data-integrity invariant.
- **Prerequisites:** Synthetic accounts are initialized in a fresh in-memory
  ledger database.
- **Data:** CSV rows `account-source` (ACC-001, opening balance 100),
  `account-destination` (ACC-002, opening balance 0), and `success` (amount 40,
  key KEY-SUCCESS).
- **Steps:**
  1. Submit the transfer from ACC-001 to ACC-002.
  2. Read the transfer record, its ledger entries, and both account balances.
  3. Reconcile account balances to opening balances plus signed entries.
- **Expected:** One `Completed` transfer, exactly two linked entries (-40 and
  +40), per-transfer and global entry sum of zero, and balances 60 and 40.
- **Automation:** `LedgerDatabaseTests.test_completed_transfer_has_balanced_entries`
  in [`test_ledger.py`](test_ledger.py).

## LED-02 — Validate transfer inputs and balance limits

- **Purpose/category:** Reject invalid and unknown input and enforce balance
  boundaries; negative, invalid-input, and boundary.
- **Prerequisites:** Fresh synthetic accounts; each independent balance
  scenario uses its own in-memory database.
- **Data:** CSV rows `account-empty`, `account-duplicate`,
  `opening-negative`, `opening-decimal`, `opening-nonnumeric`,
  `account-case-variant`, `empty-source`, `empty-destination`,
  `unknown-account`, `self-transfer`, `amount-zero`, `amount-negative`,
  `amount-decimal`, `amount-nonnumeric`, `amount-empty`, `amount-missing`,
  `key-empty`, `key-missing`, `insufficient`, `exact-balance`, and
  `zero-balance`.
- **Steps:**
  1. Try to create an empty account ID and accounts with negative, decimal,
     or nonnumeric opening balances; verify none is inserted.
  2. Try to create a duplicate account ID; verify `ACC-001` and `acc-001`
     remain distinct case-sensitive accounts.
  3. Submit requests with empty or missing account IDs, an unknown account,
     identical source and destination, empty or missing key, and zero,
     negative, decimal, nonnumeric, empty, or missing amount.
  4. Try a transfer exceeding available funds; verify balances and records are
     unchanged, then retry with a corrected amount and the same key.
  5. Transfer the exact available balance and verify the source reaches zero;
     separately try a positive transfer from a zero-balance source.
- **Expected:** Invalid requests are rejected without transfer or ledger rows.
  Insufficient funds leaves balances unchanged and does not consume the key;
  the corrected request succeeds. Exact-balance transfer succeeds; a positive
  transfer from zero balance is rejected.
- **Automation:** `LedgerDatabaseTests.test_input_and_balance_rules` in
  [`test_ledger.py`](test_ledger.py).

## LED-03 — Roll back a mid-transfer failure

- **Purpose/category:** Verify atomic rollback and retry; failure/retry.
- **Prerequisites:** Fresh in-memory database with the synthetic source and
  destination accounts.
- **Data:** CSV row `rollback` (ACC-001 to ACC-002, amount 25,
  key KEY-ROLLBACK).
- **Steps:**
  1. Snapshot account balances, total balance, transfer count, ledger count,
     and idempotency keys.
  2. Supply a test failure hook that raises `InjectedTransferFailure` after
     the debit entry is inserted and before the credit entry is inserted.
  3. Compare all state to the snapshot and verify the exception reaches the
     caller.
  4. Retry without the hook using the same key.
- **Expected:** The failed attempt leaves all state unchanged and consumes no
  key. The retry completes once with one transfer and exactly two entries;
  balances become 75 and 25.
- **Automation:** `LedgerDatabaseTests.test_mid_transfer_failure_rolls_back_then_retries`
  in [`test_ledger.py`](test_ledger.py).

## LED-04 — Reject completed idempotency-key reuse

- **Purpose/category:** Enforce idempotency and key case sensitivity;
  duplicate submission.
- **Prerequisites:** Fresh in-memory database with synthetic accounts.
- **Data:** CSV rows `duplicate-first`, `duplicate-same`,
  `duplicate-changed`, `case-key-upper`, and `case-key-lower`.
- **Steps:**
  1. Complete a transfer with KEY-DUPLICATE and snapshot records, entries, and
     balances.
  2. Retry the same key with the identical payload, then with a changed
     amount/destination.
  3. Submit transfers with KEY-CASE and key-case.
- **Expected:** Both reuses raise `DuplicateIdempotencyKeyError` and preserve
  the snapshot. The case-distinct keys are accepted separately.
- **Automation:** `LedgerDatabaseTests.test_completed_idempotency_key_cannot_be_reused`
  in [`test_ledger.py`](test_ledger.py).

## LED-05 — Prevent parallel double spending

- **Purpose/category:** Verify competing writes preserve the balance rule;
  concurrency.
- **Prerequisites:** A fresh temporary file-backed SQLite database per
  iteration; two worker threads each use a separate connection. A barrier
  releases both requests and SQLite's busy timeout allows the second writer
  to wait.
- **Data:** CSV rows `account-source` (ACC-001 balance 100),
  `account-destination` (ACC-002 balance 0), `parallel-a` (KEY-PAR-A, amount
  70), and `parallel-b` (KEY-PAR-B, amount 70).
- **Steps:**
  1. Initialize the database and accounts.
  2. Release both distinct-key transfer requests concurrently.
  3. Repeat with a fresh database 20 times and inspect results and ledger state.
- **Expected:** Every iteration has exactly one completed transfer and one
  insufficient-funds rejection, regardless of winner; final balances are 30
  and 70, with one transfer, two entries, and sum zero. The rejected key is
  not stored.
- **Limitation:** This exercises SQLite's single-writer behavior only; it does
  not establish concurrency behavior for other database engines.
- **Automation:** `LedgerDatabaseTests.test_parallel_transfers_allow_only_one_spend`
  in [`test_ledger.py`](test_ledger.py).
