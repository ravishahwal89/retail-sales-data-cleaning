"""Runs the validation cases and writes validation-results.csv (expected vs observed vs evidence).
Synthetic inputs for T02/T03 are created in ./test_inputs and are labelled SYNTHETIC."""
import csv, os, subprocess, sys, hashlib
import pandas as pd

H = "order_id,date,region,category,quantity,unit_price,unit_cost,returned\n"
os.makedirs("test_inputs", exist_ok=True)
open("test_inputs/SYNTHETIC_empty.csv", "w").write("")
open("test_inputs/SYNTHETIC_header_only.csv", "w").write(H)
open("test_inputs/SYNTHETIC_constraint_violation.csv", "w").write(H + "\n".join([
    "ORD-9001,2026-01-05,North,Office ,2,100,60,0",        # valid (category needs trim)
    "ORD-9002,2026-02-30,East,Home,1,80,50,0",            # impossible date
    "ORD-9003,2026-01-07,West,home,-3,120,70,0",          # negative quantity (violates constraint)
    "ORD-9004,2026-01-08,South,Office,2,abc,40,0",        # non-numeric price
    "ORD-9005,2026-01-09,South,Office,2,90,40,2",         # returned flag not 0/1
    "ORD-9001,2026-01-05,North,Office ,2,100,60,0",       # exact duplicate of row 1
]) + "\n")

def run(inp, out):
    p = subprocess.run([sys.executable, "clean_transactions.py", "--input", inp, "--outdir", out],
                       capture_output=True, text=True)
    return p.returncode, p.stdout.strip(), p.stderr.strip()

results = []

# T01 normal input (the supplied practice file) + independent pandas cross-check
rc, so, se = run("retail-sales-raw.csv", "out")
df = pd.read_csv("retail-sales-raw.csv", dtype=str, keep_default_na=False)
n_dup = int(df.duplicated().sum())
u = df.drop_duplicates()
bad_date = pd.to_datetime(u.date, format="%Y-%m-%d", errors="coerce").isna()
bad_price = u.unit_price.str.strip() == ""
exp_q = int((bad_date | bad_price).sum()); exp_a = len(u) - exp_q
clean = pd.read_csv("out/retail-sales-clean.csv", dtype=str)
quar = pd.read_csv("out/retail-sales-quarantine.csv", dtype=str)
ok = (rc == 0 and len(clean) == exp_a and len(quar) == exp_q and len(clean) + len(quar) + n_dup == len(df)
      and clean.order_id.is_unique and set(clean.category) == {"Electronics", "Home", "Accessories", "Office"}
      and clean.unit_price.notna().all() and pd.to_datetime(clean.date, format="%Y-%m-%d", errors="coerce").notna().all())
results.append(("T01", "Normal input: retail-sales-raw.csv (525 rows)",
    f"Exit 0; {n_dup} exact duplicates removed; {exp_q} rows quarantined (invalid date / missing price) per independent pandas check; {exp_a} clean rows; 525 = clean + quarantine + duplicates; order_id unique; 4 clean category labels",
    f"Exit {rc}; duplicates removed={n_dup}; quarantined={len(quar)}; clean={len(clean)}; sum={len(clean)+len(quar)+n_dup}; order_id unique={clean.order_id.is_unique}; categories={sorted(set(clean.category))}",
    "PASS" if ok else "FAIL", "out/quality-log.csv, out/retail-sales-clean.csv, out/retail-sales-quarantine.csv"))

# T02 missing / empty input
r1 = run("test_inputs/DOES_NOT_EXIST.csv", "out_t02a")
r2 = run("test_inputs/SYNTHETIC_empty.csv", "out_t02b")
r3 = run("test_inputs/SYNTHETIC_header_only.csv", "out_t02c")
ok = all(r[0] == 2 and r[2].startswith("ERROR:") for r in (r1, r2, r3)) and not os.path.exists("out_t02a/retail-sales-clean.csv")
results.append(("T02", "Missing file, empty file and header-only file (SYNTHETIC inputs)",
    "Each case exits with code 2 and a clear ERROR message; no clean CSV is produced; no crash/traceback",
    f"missing: exit {r1[0]} '{r1[2]}' | empty: exit {r2[0]} '{r2[2]}' | header-only: exit {r3[0]} '{r3[2]}'",
    "PASS" if ok else "FAIL", "test_inputs/SYNTHETIC_empty.csv, SYNTHETIC_header_only.csv; console output above"))

# T03 constraint violation
rc, so, se = run("test_inputs/SYNTHETIC_constraint_violation.csv", "out_t03")
q = pd.read_csv("out_t03/retail-sales-quarantine.csv", dtype=str).set_index("order_id")
c = pd.read_csv("out_t03/retail-sales-clean.csv", dtype=str)
d = pd.read_csv("out_t03/retail-sales-duplicates-removed.csv", dtype=str)
exp = {"ORD-9002": "INVALID_DATE", "ORD-9003": "INVALID_QUANTITY", "ORD-9004": "NON_NUMERIC_UNIT_PRICE", "ORD-9005": "INVALID_RETURNED_FLAG"}
ok = (rc == 0 and {k: q.loc[k, "reason"] for k in exp} == exp and list(c.order_id) == ["ORD-9001"]
      and c.category[0] == "Office" and len(d) == 1)
results.append(("T03", "Constraint violation: impossible date 2026-02-30, quantity -3, price 'abc', returned=2 (SYNTHETIC)",
    "4 bad rows quarantined with reasons INVALID_DATE, INVALID_QUANTITY, NON_NUMERIC_UNIT_PRICE, INVALID_RETURNED_FLAG; 1 valid row kept with category trimmed to 'Office'; 1 exact duplicate removed",
    f"quarantine reasons={ {k: q.loc[k,'reason'] for k in exp} }; clean ids={list(c.order_id)}; category='{c.category[0]}'; duplicates removed={len(d)}",
    "PASS" if ok else "FAIL", "out_t03/retail-sales-quarantine.csv, out_t03/retail-sales-clean.csv"))

# T04 raw data unchanged
h = hashlib.sha256(open("retail-sales-raw.csv", "rb").read()).hexdigest()
h0 = hashlib.sha256(open("/mnt/user-data/uploads/retail-sales-raw.csv", "rb").read()).hexdigest()
results.append(("T04", "Raw data left unchanged after the pipeline runs",
    "SHA-256 of raw file equals SHA-256 of the originally supplied file",
    f"supplied={h0[:16]}...; after run={h[:16]}...", "PASS" if h == h0 else "FAIL", "out/quality-log.csv row raw_file_unchanged"))

# T05 revenue calculation spot check
chk = clean.copy()
chk["exp"] = [0.0 if r == "1" else int(qq) * float(pp) for qq, pp, r in zip(chk.quantity, chk.unit_price, chk.returned)]
ok = (chk.exp - chk.line_revenue.astype(float)).abs().max() < 0.005
results.append(("T05", "line_revenue = quantity x unit_price for non-returned rows, 0 for returned rows",
    "Recomputed revenue matches line_revenue on all clean rows",
    f"max abs difference={(chk.exp - chk.line_revenue.astype(float)).abs().max():.4f}; total={chk.exp.sum():.2f}",
    "PASS" if ok else "FAIL", "out/retail-sales-clean.csv"))

with open("validation-results.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["test_id", "test_case", "expected", "observed", "pass_fail", "evidence"])
    w.writerows(results)
for r in results: print(r[0], r[4])
