# QualityFlow: database testing demo

A QA demo of database and ledger testing with Python and SQLite, built with the QualityFlow QA agent. It covers a product table and a double-entry transfer ledger, with tests for validation, rollback, duplicate keys and parallel transfers. All data is synthetic, and no database server is needed.

![Database workflow](<./demo-database-testing Workflow.svg>)

## What is tested

Ten test cases in two suites. Full steps and expected results are in [`tests/testcases.md`](tests/testcases.md).

| Case | Checks |
|---|---|
| DB-01 | Insert a product |
| DB-02 | Update a product |
| DB-03 | Query present and missing SKUs |
| DB-04 | Reject invalid products (empty or whitespace-only SKU or name, negative or non-integer quantity) |
| DB-05 | Reject a duplicate SKU |
| LED-01 | Complete a balanced transfer |
| LED-02 | Validate transfer inputs and balance limits |
| LED-03 | Roll back a mid-transfer failure |
| LED-04 | Reject reuse of a completed idempotency key |
| LED-05 | Prevent parallel double spending |

LED-05 runs 20 fresh temporary-file SQLite iterations. Each produced one completed transfer and one insufficient-funds rejection.

## Latest result

The final full run passed all 10 cases: 10 passed, 0 failed, 0 errors, 0 skipped. See [`release-checklist.md`](release-checklist.md).

One defect was found and fixed in the test harness: in LED-02, the CSV amount was passed as text, so the "unknown account" case was rejected by amount validation first. The fix converts valid numeric CSV amounts to integers. No application code was changed, and no product defect was found. Details are in [`defect.md`](defect.md).

## Tech stack

- Python 3 with the built-in `sqlite3` and `unittest` modules; no third-party dependencies
- Synthetic CSV inputs in `data/` (`products.csv`, `transfers.csv`)
- GitHub Actions workflow in `.github/workflows/ci.yml`

## Project layout

- `database.py`: products table with integer ID, unique case-sensitive SKU, name and non-negative integer quantity. Insert, update and SKU lookup.
- `ledger.py`: accounts, completed transfers and signed ledger entries. Each transfer is one SQLite write transaction, and balances are calculated from opening balances plus ledger entries.
- `tests/test_database.py` and `tests/test_ledger.py`: the unittest suites. They use isolated in-memory databases, except the parallel case, which uses a fresh temporary file database for each iteration.
- `tests/testcases.md`: test case documentation.
- `defect.md` and `release-checklist.md`: defect record and release checklist.

## Run locally

Python 3 is required. From the project folder:

```
python -m unittest discover -s tests -p "test_*.py"
```

The tests use synthetic data only and never connect to an existing or production database.

## Continuous integration

The workflow runs the same unittest command on every push and pull request (Python 3.12, Ubuntu) and uploads the test log as an artifact.

## Limitations

- SQLite serializes writers, so the concurrency result applies to this local SQLite implementation only. Other database engines are untested.
- Restart and crash durability and additional numeric boundaries are not covered.
- These local tests do not establish production readiness.
