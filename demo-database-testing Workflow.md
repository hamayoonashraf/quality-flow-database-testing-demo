# demo-database-testing Workflow

![Database workflow](demo-database-testing%20Workflow.svg)

This local demo uses Python's built-in `sqlite3` module for two separate
synthetic workflows: product management and a double-entry transfer ledger. It
does not require a separate database server.

## Components and flow

- `database.py` initializes the `products` table and provides insert, update,
  and SKU lookup operations. The caller supplies and manages the connection and
  transaction. SQLite errors are propagated to the caller.
- Products have an integer ID, a unique case-sensitive SKU, a name, and a
  nonnegative integer quantity. SKUs and names cannot be empty or consist only
  of ASCII whitespace (space, tab, line feed, vertical tab, form feed, or
  carriage return).
- `ledger.py` separately initializes accounts, completed transfers, and signed
  ledger entries. Each transfer uses one SQLite write transaction; balances are
  calculated from opening balances plus ledger entries. Accounts and keys are
  nonempty, case-sensitive text; amounts are positive whole minor units.
- `data/products.csv` and `data/transfers.csv` contain synthetic inputs.
  `tests/test_database.py` and `tests/test_ledger.py` use isolated in-memory
  databases, except the parallel ledger case, which uses a fresh temporary
  file-backed database per iteration. `tests/testcases.md` documents both
  suites.
- `qualityflowAgent-log/` contains the local interaction audit.

## Requirements and usage

Python 3 with its standard `sqlite3` module is required; no third-party
dependency is planned. Supply a SQLite connection to the relevant module and
call its initialization function before using its operations. Tests use
synthetic CSV data and never connect to an existing or production database.
SQLite serializes writers, so the concurrency case demonstrates only this
local SQLite implementation, not behavior on other database engines.

Once test execution is approved, run from the project directory:

```text
python -m unittest discover -s tests -p "test_*.py"
```
