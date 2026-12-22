import httpx, os, secrets, pyotp, hashlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from app.database import SessionLocal
from app.models import User, Loan, LedgerEntry
from app.ledger import reconcile
from app.identity import issuer, claim
from sqlalchemy import text

if (
    not os.environ.get("DB_NAME", "").startswith("qa_")
    or os.environ.get("DEMO_URL") != "http://127.0.0.1:18081"
):
    raise SystemExit("Use python qa/run.py with an isolated test server")

api = httpx.Client(base_url=os.environ["DEMO_URL"], timeout=60)


def check(response):
    if response.is_error:
        raise RuntimeError(str(response.status_code) + response.text[:150])
    return response.json()


def sign_loan(loan, l, b):
    from demo_sign import signature

    url = "/loans/" + str(loan["id"]) + "/agreement/sign"
    assert api.post(url, headers=b, json=signature(loan, "borrower")).status_code == 409
    for role, h in [("lender", l), ("borrower", b)]:
        check(api.post(url, headers=h, json=signature(loan, role)))


def register(i):
    email = f"load{i}@example.test"
    check(api.post("/auth/email-code", json={"email": email}))
    code = Path(
        ".local/mail", hashlib.sha256(email.encode()).hexdigest() + ".txt"
    ).read_text()
    pw = secrets.token_urlsafe(24)
    body = dict(
        name="Load",
        email=email,
        email_code=code,
        password=pw,
        role="lender" if i == 1 else "borrower",
    )
    account = check(api.post("/auth/register", json=body))
    return account, pw


with ThreadPoolExecutor(15) as pool:
    accounts = list(pool.map(register, range(15)))
    print("Concurrent registrations", len(accounts))
    headers = []
    for account, pw in accounts[:2]:
        setup = account["setup"]
        result = check(
            api.post(
                "/auth/login",
                data=dict(
                    username=account["email"],
                    password=pw,
                    challenge=setup["challenge"],
                    code=pyotp.TOTP(setup["secret"]).now(),
                ),
            )
        )
        h = {"Authorization": "Bearer " + result["access_token"]}
        headers.append(h)
        with SessionLocal() as db:
            signature = issuer().sign(claim(db.get(User, account["id"])).encode()).hex()
        check(api.post("/identity/verify", headers=h, json={"signature": signature}))
        check(api.post("/wallet/deposit", headers=h, json={"amount": 50000}))
    b, l = headers
    check(
        api.put(
            "/profile",
            headers=b,
            json=dict(
                monthly_income=50000,
                monthly_debt=2000,
                employment_years=5,
                bill_payment_rate=0.95,
                savings_ratio=0.2,
                topup_regularity=0.9,
            ),
        )
    )
    a = check(
        api.post("/applications", headers=b, json=dict(amount=12000, tenure_months=6))
    )
    loan = check(
        api.post(
            "/applications/" + str(a["id"]) + "/decision",
            headers=l,
            json={"approve": True, "annual_rate": 12},
        )
    )
    # A mismatch is rejected independently of account authentication.
    from demo_sign import signature

    root = "/loans/" + str(loan["id"])
    assert (
        api.post(
            root + "/agreement/sign",
            headers=l,
            json={**signature(loan, "lender"), "signature": "0" * 128},
        ).status_code
        == 403
    )
    assert api.get(root + "/agreement", headers=b).content.startswith(b"%PDF")
    sign_loan(loan, l, b)
    path = "/loans/" + str(loan["id"])
    for action, n, h, expected in [("disburse", 8, l, 1), ("repay", 10, b, 6)]:
        statuses = Counter(
            pool.map(
                lambda _: api.post(path + "/" + action, headers=h).status_code, range(n)
            )
        )
        print(action, statuses)
        assert statuses[200] == expected and statuses[409] == n - expected
    with SessionLocal() as db:
        assert db.get(Loan, loan["id"]).status == "CLOSED"
        assert (
            db.query(LedgerEntry)
            .filter_by(entity_id=loan["id"], event_type="LOAN_CLOSED")
            .count()
            == 1
        )
        report = reconcile(db)
        print(report)
        assert report["valid"]
        db.execute(text("UPDATE wallets SET balance=balance+1"))
        assert not reconcile(db)["valid"]
        db.rollback()
        try:
            db.execute(text("DELETE FROM ledger WHERE id=1"))
        except Exception:
            db.rollback()
        else:
            raise AssertionError("ledger mutable")
    assert api.get(root + "/certificate", headers=b).content.startswith(b"%PDF")
    print("concurrency and integrity passed")
    evidence = check(api.get("/applications/" + str(a["id"]) + "/evidence", headers=b))
    assert evidence["matches"]
    extreme = check(
        api.post("/applications", headers=b, json=dict(amount=400000, tenure_months=2))
    )
    assert extreme["risk"]["recommendation"] == "REJECT"
    assert (
        api.post(
            "/applications/" + str(extreme["id"]) + "/decision",
            headers=l,
            json={"approve": True, "annual_rate": 12},
        ).status_code
        == 409
    )
    extra = check(
        api.post("/applications", headers=b, json=dict(amount=12000, tenure_months=6))
    )
    loan = check(
        api.post(
            "/applications/" + str(extra["id"]) + "/decision",
            headers=l,
            json={"approve": True, "annual_rate": 12},
        )
    )
    sign_loan(loan, l, b)
    check(api.post("/loans/" + str(loan["id"]) + "/disburse", headers=l))
    from maintenance import overdue
    from datetime import date, timedelta

    for _ in range(2):
        other = check(
            api.post(
                "/applications", headers=b, json=dict(amount=12000, tenure_months=6)
            )
        )
    assert (
        api.post(
            "/applications", headers=b, json=dict(amount=12000, tenure_months=6)
        ).status_code
        == 429
    )
    decline = check(
        api.post(
            "/applications/" + str(other["id"]) + "/decision",
            headers=l,
            json={"approve": True, "annual_rate": 12},
        )
    )
    path = "/loans/" + str(decline["id"])
    check(
        api.post(path + "/agreement/sign", headers=l, json=signature(decline, "lender"))
    )
    check(
        api.post(
            path + "/agreement/sign",
            headers=b,
            json={"digest": decline["agreement"]["sha256"], "decline": True},
        )
    )
    assert api.post(path + "/disburse", headers=l).status_code == 409
    overdue(date.today() + timedelta(days=150))
    assert (
        check(api.get("/loans/" + str(loan["id"]), headers=b))["status"] == "DEFAULTED"
    )
    print("decline and signature checks passed")
    from app.security import hash_password

    with SessionLocal.begin() as db:
        db.get(User, accounts[0][0]["id"]).password_hash = hash_password(
            secrets.token_hex(20)
        )
    assert api.get("/auth/me", headers=b).status_code == 401
    print("limits, default, affordability, evidence and token invalidation passed")
