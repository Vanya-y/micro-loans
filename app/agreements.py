"""Detached participant signatures bind the exact PDF digest to each authenticated action."""

from decimal import Decimal
from datetime import date, datetime, timezone
from io import BytesIO
from hashlib import sha256
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives import hashes
from cryptography.exceptions import InvalidSignature
from reportlab.pdfgen.canvas import Canvas
from fastapi import HTTPException
from .storage import ipfs
from .ledger import append_event, canonical_json
from . import finance


def terms(loan):
    _, rows = finance.build_schedule(
        loan.principal, loan.annual_rate, loan.tenure_months, date.today()
    )
    return {
        "loan": loan.id,
        "application": loan.application_id,
        "lender": loan.lender_id,
        "borrower": loan.borrower_id,
        "principal": f"{loan.principal:.2f}",
        "rate": f"{loan.annual_rate:.2f}",
        "months": loan.tenure_months,
        "emi": f"{loan.emi_amount:.2f}",
        "total": str(sum(r["amount_due"] for r in rows)),
        "schedule": [str(r["amount_due"]) for r in rows],
    }


def render(title, lines):
    out = BytesIO()
    c = Canvas(out, pagesize=(595, 842), invariant=1)
    c.setTitle(title)

    def header():
        c.setFillColorRGB(0.02, 0.25, 0.25)
        c.rect(0, 736, 595, 106, fill=1, stroke=0)
        c.setFillColorRGB(1, 1, 1)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(40, 806, "CREDENCE    /    SYNTHETIC LENDING DEMO")
        c.setFont("Helvetica-Bold", 22)
        c.drawString(40, 764, title)
        c.setFillColorRGB(0.08, 0.17, 0.24)
        c.setFont("Helvetica", 10)
        c.drawString(40, 28, "Simulated funds only. No legal or financial obligation.")
        c.drawRightString(555, 28, str(c.getPageNumber()))
        return 704

    y = header()
    for line in lines:
        if y < 55:
            c.showPage()
            y = header()
        c.drawString(40, y, line)
        y -= 17
    c.save()
    return out.getvalue()


def draft(db, loan):
    t = terms(loan)
    pdf = render(
        "Loan agreement  /  " + str(loan.id),
        [
            f"Borrower #{loan.borrower_id}      Lender #{loan.lender_id}      Application #{loan.application_id}",
            f"Principal INR {t['principal']}       Annual interest {t['rate']}%       Term {t['months']} months",
            f"Scheduled interest INR {finance.q(Decimal(t['total']) - loan.principal)}",
            f"Monthly EMI INR {t['emi']}       Total due INR {t['total']}",
            "Both parties must sign this exact agreement before disbursement. The borrower may decline.",
            "First payment is due one month after funding. Due dates follow the funding day, capped at month end.",
            "Pay one full installment at a time. An installment 90 days overdue places this loan in default.",
            f"Full early payoff after one EMI and before the next due date costs remaining principal plus {finance.PAYOFF_PERCENT}%.",
            "Future interest is waived on early payoff. Pay due installments first.",
            "The final payment adjusts for rounding. Signatures are attached separately to this PDF digest.",
            "",
            *[
                f"Month {i:02} after funding                       INR {v}"
                for i, v in enumerate(t["schedule"], 1)
            ],
        ],
    )
    digest = sha256(pdf).hexdigest()
    loan.agreement = {
        "state": "DRAFT",
        "sha256": digest,
        "cid": ipfs(pdf).decode().strip(),
        "terms": t,
    }
    append_event(
        db,
        "AGREEMENT_CREATED",
        "loan",
        loan.id,
        {"sha256": digest, "cid": loan.agreement["cid"]},
    )


def message(a, role):
    return f"Credence/v1/{a['terms']['loan']}/{role}/{a['terms'][role]}/{a['sha256']}"


def check(a, role, proof):
    try:
        pub = ec.EllipticCurvePublicKey.from_encoded_point(
            ec.SECP256R1(), bytes.fromhex(proof["key"])
        )
        sig = bytes.fromhex(proof["signature"])
        der = utils.encode_dss_signature(
            int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")
        )
        pub.verify(der, message(a, role).encode(), ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, TypeError, KeyError):
        raise HTTPException(403, "Invalid agreement signature")


def read_pdf(loan):
    a = loan.agreement
    if not a or terms(loan) != a["terms"]:
        raise HTTPException(409, "Agreement terms changed or missing")
    pdf = ipfs(cid=a["cid"])
    if sha256(pdf).hexdigest() != a["sha256"]:
        raise HTTPException(409, "Agreement hash mismatch")
    return pdf


def sign(db, loan, role, body):
    a = dict(loan.agreement or {})
    required = "DRAFT" if role == "lender" else "OFFERED"
    if (
        loan.status != "APPROVED"
        or a.get("state") != required
        or body.digest != a["sha256"]
    ):
        raise HTTPException(409, "Refresh and review the current agreement")
    read_pdf(loan)
    if role == "borrower":
        check(a, "lender", a["lender"])
    if body.decline:
        if role != "borrower":
            raise HTTPException(403, "Only the borrower may decline")
        a["state"] = "DECLINED"
        event = "AGREEMENT_DECLINED"
    else:
        proof = {
            "key": body.key,
            "signature": body.signature,
            "time": datetime.now(timezone.utc).isoformat(),
        }
        check(a, role, proof)
        a[role] = proof
        a["state"] = "OFFERED" if role == "lender" else "ACCEPTED"
        event = "AGREEMENT_SIGNED" if role == "lender" else "AGREEMENT_ACCEPTED"
        if role == "borrower":
            a["receipt_cid"] = ipfs(canonical_json(a).encode()).decode().strip()
    loan.agreement = a
    append_event(
        db,
        event,
        "loan",
        loan.id,
        {
            "agreement": a["sha256"],
            "role": role,
            "proof": sha256(canonical_json(a).encode()).hexdigest(),
            "receipt": a.get("receipt_cid"),
        },
    )


def require_signed(loan):
    a = loan.agreement or {}
    if a.get("state") != "ACCEPTED":
        raise HTTPException(409, "Both signatures required before funding")
    read_pdf(loan)
    for role in ("borrower", "lender"):
        check(a, role, a[role])
    if (
        ipfs(cid=a["receipt_cid"])
        != canonical_json({k: v for k, v in a.items() if k != "receipt_cid"}).encode()
    ):
        raise HTTPException(409, "Signature receipt changed")
