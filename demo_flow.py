"""
End-to-end check of the whole lending flow against the RUNNING server.
Start the API first (uvicorn app.main:app --reload), then in a second terminal:
    python demo_flow.py
Enroll admin and auditor in the dashboard first.
"""
import pyotp
from getpass import getpass
import json
import secrets
from pathlib import Path
import sys
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal

import os
from hashlib import sha256
BASE = os.getenv("DEMO_URL","http://127.0.0.1:8000")


def mailbox(email):
    status, _ = call("POST","/auth/email-code",{"email":email})
    if status != 200:
        raise RuntimeError("Enable DEMO_MAIL for synthetic registrations")
    return Path(".local/mail",sha256(email.encode()).hexdigest()+".txt").read_text()

checks = []


def call(method, path, body=None, token=None, form=False):
    data, headers = None, {}
    if body is not None:
        if isinstance(body, bytes):
            data = body
            headers["Content-Type"] = "application/octet-stream"
        elif form:
            data = urllib.parse.urlencode(body).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as r:
            if r.headers.get_content_type() == "application/octet-stream":
                return r.status, r.read()
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw or b"null")
        except ValueError:
            return e.code, {"detail": raw.decode(errors="replace")}
    except urllib.error.URLError as e:
        sys.exit(f"Cannot reach {BASE}. Is the server running? ({e.reason})")


def check(name, ok, extra=""):
    checks.append(bool(ok))
    print(("PASS  " if ok else "FAIL  ") + name + (f"   {extra}" if extra else ""))


def login(email, pw, registration=None):
    setup = registration["setup"] if registration else None
    if setup:
        code = pyotp.TOTP(setup["secret"]).now()
    else:
        role = "admin" if email.startswith("issuer") else "auditor"
        seed = os.getenv("TEST_"+role.upper()+"_TOTP")
        code = pyotp.TOTP(seed).now() if seed else getpass(f"Fresh authenticator code for {email}: ")
    s, d = call("POST", "/auth/login", {"username": email, "password": pw, "code": code, "challenge": setup["challenge"] if setup else ""}, form=True)
    return d.get("access_token") if isinstance(d, dict) else None


n, pw = secrets.token_hex(6), secrets.token_urlsafe(20)
b_email, l_email = f"borrower{n}@example.test", f"lender{n}@example.test"

s, borrower = call("POST", "/auth/register", {"name": "Demo Borrower", "email": b_email, "email_code":mailbox(b_email), "password": pw, "role": "borrower"})
check("register borrower", s == 201, f"status {s}")
s, lender = call("POST", "/auth/register", {"name": "Demo Lender", "email": l_email, "email_code":mailbox(l_email), "password": pw, "role": "lender"})
check("register lender", s == 201, f"status {s}")
bt, lt = login(b_email, pw, borrower), login(l_email, pw, lender)
check("both users can log in", bool(bt and lt))
if not (bt and lt):
    sys.exit("Login failed, cannot continue")

at = login("issuer@local.demo", Path(__file__).with_name(".local").joinpath("admin-password").read_text())
check("admin login", bool(at))
issue = f"/identity/{borrower['id']}/issue"
check("borrower cannot issue proofs", call("POST", issue, token=bt)[0] == 403)
request = {"amount": "12000", "tenure_months": 6}
check("unsigned application blocked", call("POST", "/applications", request, bt)[0] == 403)
s, proof = call("POST", issue, {"reference":"DEMO-B"+n.upper()}, token=at)
check("admin issues signed identity", s == 200)
check("forged proof rejected", call("POST", "/identity/verify", {"signature": "0"*128}, bt)[0] == 403)
s, result = call("POST", "/identity/verify", {"signature": proof["signature"]}, bt)
check("signed identity verified", s == 200 and result["kyc_verified"])

s, d = call("POST", "/applications", {"amount": "12000.00", "tenure_months": 6}, bt)
check("apply without profile is refused", s == 400, d.get("detail", ""))

profile = {"monthly_income": "30000", "monthly_debt": "4000", "employment_years": "2.5",
           "bill_payment_rate": "0.92", "topup_regularity": "0.85", "savings_ratio": "0.12"}
s, _ = call("PUT", "/profile", profile, bt)
check("borrower saves financial profile", s == 200, f"status {s}")

_, second = call("POST", "/applications", request, bt)
decision = f"/applications/{second['id']}/decision"
check("unverified lender blocked", call("POST", decision, {"approve": True, "annual_rate": 12}, lt)[0] == 403)
check("borrower proof cannot verify lender", call("POST", "/identity/verify", {"signature":proof["signature"]}, lt)[0] == 403)
check("duplicate identity refused",call("POST",f"/identity/{lender['id']}/issue",{"reference":"DEMO-B"+n.upper()},token=at)[0]==409)
_, signed = call("POST", f"/identity/{lender['id']}/issue", {"reference":"DEMO-L"+n.upper()}, token=at)
check("signed lender verified", call("POST", "/identity/verify", {"signature": signed["signature"]}, lt)[0] == 200)
check("blank rejection refused", call("POST", decision, {"approve": False, "note": " "}, lt)[0] == 422)
reason = "Please provide updated income records"
s, rejected = call("POST", decision, {"approve": False, "note": reason}, lt)
check("lender rejects", s == 200 and rejected["status"] == "REJECTED")
path = f"/loans/{rejected['id']}"
check("borrower sees reason", call("GET", path, token=bt)[1]["decision_note"] == reason)
check("rejected loan cannot be funded", call("POST", path + "/disburse", token=lt)[0] == 409)

s, app = call("POST", "/applications", {"amount": "12000.00", "tenure_months": 6, "purpose": "Shop inventory"}, bt)
check("apply -> instant AI assessment", s == 201 and app.get("status") == "RISK_ASSESSED", f"status {s}")
if s != 201:
    sys.exit(f"Application failed: {app}")
data = b"synthetic income record"
s, doc = call("POST", f"/applications/{app['id']}/documents", data, bt)
check("IPFS upload", s == 201 and doc["cid"].startswith("b"))
file_path = f"/documents/{doc['document_id']}"
check("verified lender can read submitted document", call("GET", file_path, token=lt) == (200,data))
check("replica download matches",call("GET",file_path+"?replica=true",token=bt)==(200,data))
check("IPFS download matches", call("GET", file_path, token=bt) == (200, data))
check("original document verified", call("POST", file_path+"/verify", data, bt) == (200, {"valid": True}))
check("changed document detected", call("POST", file_path+"/verify", data+b"x", bt) == (200, {"valid": False}))

risk = app["risk"]
print(f"      risk score {risk['risk_score']}  band {risk['risk_band']}  AI suggests {risk['recommendation']}")
for e in risk["explanation"]:
    print(f"      - {e['text']}  ({e['impact']})")

s, d = call("POST", f"/applications/{app['id']}/decision", {"approve": True, "annual_rate": "12.00"}, bt)
check("borrower cannot approve own loan", s == 403, f"status {s}")

s, apps = call("GET", "/applications?status=RISK_ASSESSED", token=lt)
check("lender sees application awaiting decision", s == 200 and any(a["id"] == app["id"] for a in apps))

s, loan = call("POST", f"/applications/{app['id']}/decision",
               {"approve": True, "annual_rate": "12.00", "note": "Good repayment signals"}, lt)
check("lender approves", s == 200 and loan.get("status") == "APPROVED", f"EMI {loan.get('emi_amount')}")
loan_id = loan["id"]
from demo_sign import signature
check("unsigned funding denied",call("POST",f"/loans/{loan_id}/disburse",token=lt)[0]==409)
for role,token in [("lender",lt),("borrower",bt)]:
    check(role+" signs",call("POST",f"/loans/{loan_id}/agreement/sign",signature(loan,role),token)[0]==200)

s, d = call("POST", f"/loans/{loan_id}/repay", token=bt)
check("repaying before funding is blocked", s == 409, d.get("detail", ""))

s, d = call("POST", f"/loans/{loan_id}/disburse", token=lt)
check("empty lender wallet blocked", s == 400 and d["detail"] == "Insufficient wallet balance")
s, d = call("POST", "/wallet/deposit", {"amount": "50000.00"}, lt)
check("lender tops up wallet", s == 200 and Decimal(d["balance"]) == Decimal("50000.00"))

s, d = call("POST", f"/loans/{loan_id}/disburse", token=lt)
check("lender disburses funds", s == 200 and d.get("status") == "FUNDED" and len(d.get("schedule", [])) == 6)
s, d2 = call("POST", f"/loans/{loan_id}/disburse", token=lt)
check("double disbursement is blocked", s == 409, d2.get("detail", ""))

s, w = call("GET", "/wallet", token=bt)
check("borrower received 12000.00", s == 200 and Decimal(w["balance"]) == Decimal("12000.00"), w.get("balance", ""))

s, d = call("POST", f"/loans/{loan_id}/repay", {"amount": "13000"}, bt)
check("overpayment blocked", s == 422 and "exactly" in d["detail"])
check("wallet unchanged", call("GET", "/wallet", token=bt)[1] == w)

status = None
for i in range(1, 7):
    s, d = call("POST", f"/loans/{loan_id}/repay", token=bt)
    if i == 6:
        check("insufficient repayment balance blocked", s == 400 and d["detail"] == "Insufficient wallet balance")
        call("POST", "/wallet/deposit", {"amount": "1000.00"}, bt)
        s, d = call("POST", f"/loans/{loan_id}/repay", token=bt)
    status = d.get("status") if s == 200 else None
    check(f"repayment {i}/6", s == 200, f"loan status {status}" if s == 200 else d.get("detail", ""))
check("loan is CLOSED after the last installment", status == "CLOSED")

s, d = call("POST", f"/loans/{loan_id}/repay", token=bt)
check("repaying a closed loan is blocked", s == 409, d.get("detail", ""))

s, hist = call("GET", f"/loans/{loan_id}/history", token=bt)
events = [h["event_type"] for h in hist] if s == 200 else []
print("      ledger events:", " > ".join(events))
check("ledger recorded all 15 events", events == ["LOAN_APPLIED", "RISK_SCORED", "DOCUMENT_ADDED", "LOAN_APPROVED",
                                                  "AGREEMENT_CREATED","AGREEMENT_SIGNED","AGREEMENT_ACCEPTED","FUNDS_DISBURSED"] + ["REPAYMENT_MADE"] * 6 + ["LOAN_CLOSED"])

entry = hist[2]["id"]
simulation = f"/ledger/simulate-tamper/{entry}"
check("borrower blocked from tamper simulation", call("POST", simulation, token=bt)[0] == 403)
s, simulated = call("POST", simulation, token=at)
check("admin detects exact changed entry", s == 200 and not simulated["valid"] and simulated["first_invalid_id"] == entry)
s, v = call("GET", "/ledger/verify")
check("ledger chain verifies", s == 200 and v.get("valid") is True,
      f"{v.get('entries_checked')} entries checked")

auditor = login("auditor@local.demo", Path(__file__).with_name(".local").joinpath("auditor-password").read_text())
check("auditor login", bool(auditor))
check("auditor sees timeline", call("GET", f"/loans/{loan_id}/history", token=auditor) == (200, hist))
check("auditor verifies stored bytes", call("GET", file_path + "/integrity", token=auditor)[1]["valid"])
check("auditor detects candidate mismatch", call("POST", file_path + "/verify", data+b"x", auditor) == (200, {"valid":False}))
check("auditor cannot download", call("GET", file_path, token=auditor)[0] == 403)
for endpoint, payload in [
    ("/wallet/deposit", {"amount":1}), ("/blockchain/sync", {}), ("/blockchain/workflow", {}),
    ("/products", {}), (decision, {"approve":False, "note":"test"}), (issue, {}),
    (simulation, {}), ("/applications",request), (f"/loans/{loan_id}/repay",None)
]:
    check("auditor blocked from "+endpoint, call("POST", endpoint, payload, auditor)[0] == 403)

if "--chain" in sys.argv:
    s, workflow = call("POST", "/blockchain/workflow", token=at)
    check("isolated Solidity transitions", s == 200 and len(workflow["steps"]) == 20 and
          sum(step["blocked"] for step in workflow["steps"]) == 7)
    check("borrower cannot anchor", call("POST", "/blockchain/sync", token=bt)[0] == 403)
    s, result = call("POST", "/blockchain/sync", token=at)
    check("admin anchors hashes", s == 200 and result["valid"], str(result.get("address", result.get("detail"))))
    s, result = call("GET", "/blockchain/verify",token=at)
    check("all hashes match Hardhat", s == 200 and result["valid"] and result["anchored"] == v["entries_checked"])
    for item, expected in [(loan_id, "CLOSED"), (rejected["id"], "REJECTED")]:
        s, result = call("GET", f"/blockchain/loans/{item}", token=bt)
        check("on-chain status " + expected, s == 200 and result["status"] == expected)
    s, result = call("POST", "/blockchain/sync", token=at)
    s2, audit = call("GET", f"/blockchain/loans/{loan_id}", token=auditor)
    check("auditor verifies confirmed loan events", s2 == 200 and
          [r["status"] for r in audit["receipts"]] == ["APPROVED","OFFERED","ACCEPTED","FUNDED"] + ["REPAYING"]*6 + ["CLOSED"])
    check("repeat sync writes nothing", s == 200 and result["transactions"] == [])

s,_ = call("POST",f"/identity/{borrower['id']}/revoke",token=at)
check("revoked proof cannot be replayed",s==200 and call("POST","/identity/verify",{"signature":proof["signature"]},bt)[0]==403)
print(f"\n{sum(checks)}/{len(checks)} checks passed")
sys.exit(0 if all(checks) else 1)
