# Defect record

## Resolved: LED-02 test input amount was not converted from CSV text

- **Status:** Resolved; focused regression and full suite passed after the
  approved test-harness fix.
- **Impact:** The first full run errored before the `unknown-account` scenario
  reached account lookup, so that assertion was not verified in the initial
  run. This was a test-data conversion issue, not evidence of a product defect.
- **Reproduction:** Run
  `python -m unittest discover -s tests -p 'test_*.py'`. The LED-02
  `unknown-account` subtest passed its CSV amount as text to the transfer
  function.
- **Expected:** A valid integer amount with an unknown account is rejected by
  account lookup, and no transfer or ledger entries are written.
- **Actual before fix:** Amount validation rejected the string first with
  `InvalidTransferError`.
- **Root cause:** The test harness converted amounts only for selected cases
  and left ordinary numeric CSV inputs as strings.
- **Approved fix:** In `tests/test_ledger.py`, convert valid numeric CSV
  amounts to integers while preserving decimal, nonnumeric, empty, and missing
  values as invalid test inputs. No application code was changed.
- **Evidence:** [Original failure snapshot](failure-evidence/run-20261221-121706/LED-02-unknown-account.txt);
  [focused and full retest evidence](test-evidence/run-20261221-122108/LED-02-retest.txt).

No product behavior defect was verified in these local test runs.
