#!/usr/bin/env python3
"""Task 01 - Clean transaction records (SWYNEX Data Analyst Internship, synthetic data).

Workflow: raw CSV -> exact-duplicate removal (keep first) -> trim/standardise category
-> strict validation (date, unit_price, quantity, returned) -> clean CSV + quarantine CSV
+ quality log. The raw input file is never modified.

Usage: python clean_transactions.py --input retail-sales-raw.csv --outdir output
Exit codes: 0 ok, 2 input missing/empty/unreadable, 3 reconciliation failed.
"""
import argparse, csv, hashlib, os, sys
from datetime import datetime

FIELDS = ["order_id", "date", "region", "category", "quantity", "unit_price", "unit_cost", "returned"]


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def read_rows(path):
    if not os.path.isfile(path):
        raise FileNotFoundError(f"input file not found: {path}")
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError("input file is empty (no header row)")
        missing = [c for c in FIELDS if c not in reader.fieldnames]
        if missing:
            raise ValueError(f"missing required columns: {missing}")
        rows = [{k: (v if v is not None else "") for k, v in r.items()} for r in reader]
    if not rows:
        raise ValueError("input file has a header but no data rows")
    return rows


def validate(row):
    """Return list of reason codes; empty list = row is valid."""
    reasons = []
    try:
        datetime.strptime(row["date"].strip(), "%Y-%m-%d")
    except ValueError:
        reasons.append("INVALID_DATE")
    price = row["unit_price"].strip()
    if price == "":
        reasons.append("MISSING_UNIT_PRICE")
    else:
        try:
            if float(price) <= 0:
                reasons.append("NON_POSITIVE_UNIT_PRICE")
        except ValueError:
            reasons.append("NON_NUMERIC_UNIT_PRICE")
    try:
        q = float(row["quantity"].strip())
        if q <= 0 or q != int(q):
            reasons.append("INVALID_QUANTITY")
    except ValueError:
        reasons.append("INVALID_QUANTITY")
    if row["returned"].strip() not in ("0", "1"):
        reasons.append("INVALID_RETURNED_FLAG")
    return reasons


def clean(input_path, outdir):
    os.makedirs(outdir, exist_ok=True)
    raw_hash_before = sha256(input_path)
    rows = read_rows(input_path)
    n_raw = len(rows)

    # Step 1: exact duplicates (all 8 fields identical) - keep first copy
    seen, unique, dups = set(), [], []
    for i, r in enumerate(rows, start=2):  # +2 = spreadsheet row incl. header
        key = tuple(r[c] for c in FIELDS)
        if key in seen:
            dups.append({**{c: r[c] for c in FIELDS}, "source_row": i, "reason": "EXACT_DUPLICATE"})
        else:
            seen.add(key)
            unique.append((i, r))

    # Step 2/3: standardise + validate
    accepted, quarantined, fixes = [], [], {"category_trimmed": 0, "category_recased": 0}
    for i, r in unique:
        r = dict(r)
        cat_raw = r["category"]
        cat = cat_raw.strip()
        if cat != cat_raw:
            fixes["category_trimmed"] += 1
        cat_std = cat.title()
        if cat_std != cat:
            fixes["category_recased"] += 1
        r["category"] = cat_std
        for c in ("order_id", "region", "date", "quantity", "unit_price", "unit_cost", "returned"):
            r[c] = r[c].strip()
        reasons = validate(r)
        if reasons:
            quarantined.append({**{c: r[c] for c in FIELDS}, "source_row": i, "reason": ";".join(reasons)})
        else:
            q, p = int(float(r["quantity"])), float(r["unit_price"])
            r["line_revenue"] = f"{q * p:.2f}" if r["returned"] == "0" else "0.00"
            r["source_row"] = i
            accepted.append(r)

    # Remaining ID check: same order_id with *different* content is flagged, not deleted
    id_counts = {}
    for r in accepted:
        id_counts[r["order_id"]] = id_counts.get(r["order_id"], 0) + 1
    conflicting_ids = sorted(k for k, v in id_counts.items() if v > 1)

    out_fields = FIELDS + ["line_revenue", "source_row"]
    q_fields = FIELDS + ["source_row", "reason"]
    paths = {
        "clean": os.path.join(outdir, "retail-sales-clean.csv"),
        "quarantine": os.path.join(outdir, "retail-sales-quarantine.csv"),
        "duplicates": os.path.join(outdir, "retail-sales-duplicates-removed.csv"),
        "log": os.path.join(outdir, "quality-log.csv"),
    }
    for key, data, fields in (("clean", accepted, out_fields), ("quarantine", quarantined, q_fields),
                              ("duplicates", dups, q_fields)):
        with open(paths[key], "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(data)

    reason_counts = {}
    for q in quarantined:
        for rc in q["reason"].split(";"):
            reason_counts[rc] = reason_counts.get(rc, 0) + 1
    reconciled = n_raw == len(accepted) + len(quarantined) + len(dups)
    raw_unchanged = sha256(input_path) == raw_hash_before
    log = [
        ("rows_in_raw_file", n_raw, "Data rows read from the raw CSV (header excluded)"),
        ("exact_duplicates_removed", len(dups), "All 8 fields identical to an earlier row; first copy kept"),
        ("rows_after_dedup", len(unique), "Rows entering validation"),
        ("category_labels_trimmed", fixes["category_trimmed"], "Leading/trailing spaces removed"),
        ("category_labels_recased", fixes["category_recased"], "Lower-case labels converted to Title Case"),
        ("rows_quarantined_total", len(quarantined), "Failed at least one validation rule; see quarantine file"),
    ]
    for rc, n in sorted(reason_counts.items()):
        log.append((f"quarantine_{rc.lower()}", n, f"Rows quarantined with reason {rc}"))
    log += [
        ("rows_accepted_clean", len(accepted), "Rows written to clean CSV"),
        ("order_ids_still_repeated_in_clean", len(conflicting_ids), "Same order_id, different content (kept, flagged)"),
        ("reconciliation_raw_eq_clean_plus_quarantine_plus_dups", "PASS" if reconciled else "FAIL",
         f"{n_raw} = {len(accepted)} + {len(quarantined)} + {len(dups)}"),
        ("raw_file_unchanged", "PASS" if raw_unchanged else "FAIL", f"SHA-256 {raw_hash_before[:16]}... before and after"),
        ("returned_rows_in_clean", sum(1 for r in accepted if r["returned"] == "1"), "Kept; line_revenue set to 0.00"),
        ("total_line_revenue_clean", f"{sum(float(r['line_revenue']) for r in accepted):.2f}", "quantity x unit_price, non-returned rows only"),
    ]
    with open(paths["log"], "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["check", "value", "note"])
        w.writerows(log)
    return {"paths": paths, "raw": n_raw, "dups": len(dups), "accepted": len(accepted),
            "quarantined": len(quarantined), "reasons": reason_counts, "reconciled": reconciled,
            "raw_unchanged": raw_unchanged, "repeated_ids": conflicting_ids}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--outdir", default="output")
    a = ap.parse_args(argv)
    try:
        res = clean(a.input, a.outdir)
    except (FileNotFoundError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    print({k: v for k, v in res.items() if k != "paths"})
    return 0 if res["reconciled"] and res["raw_unchanged"] else 3


if __name__ == "__main__":
    sys.exit(main())
