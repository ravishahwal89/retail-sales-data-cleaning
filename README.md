# Task 01 - Clean Transaction Records
SWYNEX Technologies | Data Analyst Internship | Retail Profitability (simulated project)
All data is synthetic practice data supplied by the programme. No personal data or credentials are used.

## Deliverables
| File | Purpose |
|---|---|
| `retail-sales-raw.csv` | Original input, unchanged (SHA-256 checked) |
| `retail-sales-clean.csv` | Clean output: 483 rows (+ `line_revenue`, `source_row`) |
| `retail-sales-quarantine.csv` | 17 rows rejected, each with a reason code |
| `retail-sales-duplicates-removed.csv` | 25 exact duplicates removed |
| `quality-log.csv` | Counts, reconciliation and checks |
| `validation-results.csv` | Tests: expected vs observed vs evidence |
| `clean_transactions.py`, `run_validation.py` | Reproducible workflow |

## Workflow (original to output)
1. Read raw CSV as text (no type guessing; `order_id` kept as text).
2. Remove **exact duplicates** (all 8 fields identical), keeping the first copy: 525 -> 500.
3. Trim spaces and standardise case of `category` (`'home '` -> `Home`).
4. Validate each row; failures go to quarantine, not deleted silently:
   - `date` must be a real `YYYY-MM-DD` date (strict parsing) -> `INVALID_DATE`
   - `unit_price` must be present, numeric and > 0 -> `MISSING_UNIT_PRICE` / `NON_NUMERIC_UNIT_PRICE` / `NON_POSITIVE_UNIT_PRICE`
   - `quantity` must be a positive whole number -> `INVALID_QUANTITY`
   - `returned` must be 0 or 1 -> `INVALID_RETURNED_FLAG`
5. Compute `line_revenue = quantity x unit_price` for non-returned rows; returned rows are kept with `0.00`.
6. Reconcile: **525 = 483 clean + 17 quarantined + 25 duplicates**.

## Findings on the supplied file
- 25 exact duplicate rows (every duplicate order_id was an identical copy; no order_id had conflicting content).
- 12 `invalid-date` values and 10 missing `unit_price` values in the raw file. After de-duplication this is 10 and 8 rows; one row has both problems, so 17 rows are quarantined.
- 8 category labels had stray spaces and lower case.
- Total `line_revenue` of clean, non-returned rows: 699,180.00 (fictional currency units).

## How to run
```
python clean_transactions.py --input retail-sales-raw.csv --outdir output
python run_validation.py
```
Requires Python 3.8+; `pandas` is needed only for `run_validation.py`.
Exit codes: 0 ok, 2 input missing/empty/invalid, 3 reconciliation or raw-file check failed.

## Assumptions
- Rows are duplicates only if all 8 fields match. Rows with equal amounts but different order_id are distinct transactions.
- Quarantined rows are not repaired or imputed; a reviewer or the data owner must supply the correct value.
- Returned orders stay in the clean file (they are valid transactions) with zero revenue.
- `unit_cost` is not validated beyond being present (none missing in this file).

## Limitations
- `region` values are not checked against a master list; all four observed values looked valid.
- Dates are checked for format and calendar validity only, not business plausibility (the range found was 2026-01-01 to 2026-05-30).
- Test inputs for T02/T03 are small SYNTHETIC files created for validation (in `test_inputs/`).
