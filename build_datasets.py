"""Build offline research CSVs without reading application accounts or MySQL."""
import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import numpy as np
import xlrd
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "datasets"
UCI_SHA = "30c6be3abd8dcfd3e6096c828bad8c2f011238620f5369220bd60cfc82700933"


def source(name, checksum):
    path = OUT / name
    if hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
        raise ValueError(f"Unexpected source revision for {name}")
    return path


def write(name, fields, rows):
    with (OUT / name).open("w", newline="", encoding="utf8") as file:
        writer = csv.writer(file)
        writer.writerow(fields)
        writer.writerows(rows)


def lending():
    path = source("lending_club_original.csv", "50561436dd63f94233e341a418f00326421b65363cb3eb527b11e2e623a5dd41")
    with path.open(encoding="utf8", newline="") as file:
        raw = list(csv.DictReader(file))
    assert len(raw) == len({r["rownames"] for r in raw}) == 10000
    mapping = {
        "application_type": "application_type", "loan_purpose": "purpose",
        "annual_income": "annual_income_usd", "emp_length": "employment_years",
        "debt_to_income": "debt_to_income_pct", "delinq_2y": "delinquencies_2y",
        "account_never_delinq_percent": "accounts_never_late_pct",
        "loan_amount": "principal_usd", "term": "tenure_months",
        "interest_rate": "annual_rate_pct", "installment": "installment_usd",
        "grade": "source_grade", "loan_status": "loan_status", "balance": "balance_usd",
        "paid_total": "total_paid_usd", "paid_principal": "principal_paid_usd",
        "paid_interest": "interest_paid_usd", "paid_late_fees": "late_fees_paid_usd"}
    rows = []
    for r in raw:
        month, year = r["issue_month"].split("-")
        when = year + "-" + {"Jan":"01", "Feb":"02", "Mar":"03"}[month]
        monthly = (Decimal(r["annual_income"])/12).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
        assert Decimal(r["loan_amount"]) > 0 and int(r["term"]) > 0
        rows.append([f"LC-{int(r['rownames']):05}", when, monthly, *[r[k] for k in mapping]])
    write("issued_loans.csv", ["loan_ref","issue_month","monthly_income_usd",*mapping.values()], rows)
    write("loan_columns.csv", ["export","original"], [
        ("loan_ref","Prefixed rownames"),("issue_month","issue_month in YYYY-MM"),
        ("monthly_income_usd","annual_income divided by 12"),*[(v,k) for k,v in mapping.items()]])
    return Counter(r["loan_status"] for r in raw)


def credit_data():
    """Use the same validated source and row splits for CSVs and evaluation."""
    path = source("uci_original.xls", UCI_SHA)
    sheet = xlrd.open_workbook(str(path)).sheet_by_index(0)
    headers = sheet.row_values(1)
    assert headers[2:6] == ["SEX", "EDUCATION", "MARRIAGE", "AGE"]
    data = np.array([sheet.row_values(i) for i in range(2,sheet.nrows)], dtype=float)
    assert data.shape == (30000,25) and np.isfinite(data).all() and np.equal(data,data.astype(int)).all()
    data = data.astype(int)
    y = data[:,-1]
    assert set(y)=={0,1} and len(set(data[:,0]))==len(y)
    fit, test = train_test_split(np.arange(len(y)),test_size=6000,stratify=y,random_state=42)
    fit, cal = train_test_split(fit,test_size=6000,stratify=y[fit],random_state=43)
    return headers, data, (fit, cal, test)


def cards():
    _, data, (fit, cal, test) = credit_data()
    y = data[:, -1]
    refs = [f"TW-{n:05}" for n in data[:,0]]
    features = ["credit_limit_twd"] + [f"{field}_{i}" for field in ["status","bill_twd","payment_twd"] for i in range(1,7)]
    splits = {}
    for label, indices in [("train",fit),("calibration",cal),("test",test)]:
        write("credit_"+label+".csv",["account_ref",*features,"default_next_month"],
              ([refs[i],data[i,1],*data[i,6:]] for i in indices))
        splits[label] = {"accounts":len(indices),"defaults":int(y[indices].sum())}
    write("monthly_history.csv",["account_ref","month","status_code","bill_twd","payment_twd"],
          ([ref,f"2005-{9-j:02}",row[6+j],row[12+j],row[18+j]]
           for ref,row in zip(refs,data) for j in reversed(range(6))))
    return splits


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    summary = {"issued_loan_status":lending(),"credit_accounts":cards()}
    print(json.dumps(summary,indent=2))
    (OUT/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf8")
