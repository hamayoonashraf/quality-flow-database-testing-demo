# Database QA directive

## Scope and implementation

This local synthetic-data demo has two separate Python/SQLite workflows:

- The product workflow in [`database.py`](database.py) creates, updates, and
  queries products. Its five existing tests and `data/products.csv` were
  preserved unchanged during the ledger addition.
- The transfer-ledger workflow in [`ledger.py`](ledger.py) manages accounts,
  completed transfers, and signed ledger entries. Transfers run in one
  SQLite write transaction; balances are calculated from opening balances plus
  entries. Synthetic account and transfer inputs are in
  [`data/transfers.csv`](data/transfers.csv).

The [workflow guide](demo-database-testing%20Workflow.md) and
[workflow diagram](demo-database-testing%20Workflow.svg) describe both flows.
The [test-case document](tests/testcases.md), [product tests](tests/test_database.py),
and [ledger tests](tests/test_ledger.py) cover the product cases and LED-01
through LED-05. No third-party dependency or separate database server is
required.

## Execution evidence

Environment: Python 3.13.7 and SQLite 3.50.4. `PYTHONDONTWRITEBYTECODE=1`.
All test data was synthetic. Product and ledger functional cases used isolated
in-memory databases; the parallel ledger case used a fresh temporary
file-backed database for each of 20 iterations, with two threads and separate
connections. No browser pages or external services were used.

The first full run on 2026-12-21 at 12:17:06 +07:00 used
`python -m unittest discover -s tests -p 'test_*.py'`: 10 test methods ran,
9 passed and one errored. The LED-02 unknown-account subtest supplied a normal
CSV amount as text, causing input validation to raise before account lookup.
The [original failure snapshot](failure-evidence/run-20261221-121706/LED-02-unknown-account.txt)
was preserved. With explicit approval, `tests/test_ledger.py` was corrected to
convert valid numeric CSV values to integers while retaining intentional
invalid inputs.

The focused command
`python -m unittest discover -s tests -p 'test_ledger.py' -k test_input_and_balance_rules`
passed: 1 test, 0 failures, 0.031 seconds, exit code 0.

The subsequent full command
`python -m unittest discover -s tests -p 'test_*.py'` passed: 10 test methods,
0 failures, 0 errors, 0 skipped, 3.070 seconds, exit code 0. This run included
the five existing product tests and LED-01 through LED-05. The
[focused and full retest evidence](test-evidence/run-20261221-122108/LED-02-retest.txt)
contains the captured outputs.

## Findings and limitations

The verified error was a test-harness data-conversion issue; it is resolved
and did not establish a product behavior defect. See [defect.md](defect.md).
The test suite does not establish process-crash/restart durability or
concurrency behavior on database engines other than SQLite. No browser report,
screenshots, or traces exist because these tests do not launch a browser.
Results are not evidence of production readiness. See
[release-checklist.md](release-checklist.md) and the
[local interaction audit](qualityflowAgent-log/2026-12-21.md).
