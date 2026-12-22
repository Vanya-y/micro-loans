import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import mfa
from app.main import app
from app.database import get_db
from app.models import User, LedgerEntry, Wallet
from app.security import hash_password


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(mfa, "LOCAL", tmp_path)
    monkeypatch.setattr(mfa.settings, "demo_mail", True)
    (tmp_path / "authenticator.key").write_bytes(Fernet.generate_key())
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    User.__table__.create(engine)
    LedgerEntry.__table__.create(engine)
    Wallet.__table__.create(engine)
    ids = iter(range(2, 100))

    def assign(mapper, connection, row):
        if row.id is None:
            row.id = next(ids)

    event.listen(User, "before_insert", assign)
    event.listen(LedgerEntry, "before_insert", assign)
    with Session(engine) as db:
        db.add(
            User(
                id=1,
                name="Test",
                email="test@example.test",
                role="lender",
                password_hash=hash_password("test-password"),
            )
        )
        db.commit()

    def session():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_db] = session
    try:
        yield TestClient(app)
    finally:
        event.remove(User, "before_insert", assign)
        event.remove(LedgerEntry, "before_insert", assign)
        app.dependency_overrides.pop(get_db)
        engine.dispose()


def mail(client, email):
    assert client.post("/auth/email-code", json={"email": email}).status_code == 200
    return (mfa.LOCAL / "mail" / (mfa.digest(email) + ".txt")).read_text()


def login(client, email, code="", challenge=""):
    return client.post(
        "/auth/login",
        data=dict(
            username=email, password="test-password", code=code, challenge=challenge
        ),
    )


@pytest.mark.parametrize("role", ["borrower", "lender"])
def test_registration(client, role):
    email = role + "@example.test"
    result = client.post(
        "/auth/register",
        json=dict(
            name="Demo",
            email=email,
            email_code=mail(client, email),
            password="test-password",
            role=role,
        ),
    )
    assert result.status_code == 201
    setup = result.json()["setup"]
    assert setup["qr"] and "access_token" not in result.json()
    otp = pyotp.TOTP(setup["secret"])
    assert login(client, email, "invalid", setup["challenge"]).status_code == 403
    first = otp.now()
    result = login(client, email, first, setup["challenge"]).json()
    assert len(result["codes"]) == 8
    assert login(client, email, first, setup["challenge"]).status_code == 403
    assert login(client, email).status_code == 403
    assert login(client, email, first).status_code == 403
    assert "access_token" in login(client, email, otp.at(mfa.time.time() + 30)).json()


def test_existing_account_and_recovery(client):
    email = "test@example.test"
    assert login(client, email).status_code == 403
    setup = login(client, email, mail(client, email)).json()
    assert "access_token" not in setup
    result = login(
        client, email, pyotp.TOTP(setup["secret"]).now(), setup["challenge"]
    ).json()
    headers = {"Authorization": "Bearer " + result["access_token"]}
    assert client.get("/auth/me", headers=headers).status_code == 200
    recovery = result["codes"][0]
    new = login(client, email, recovery).json()
    assert "access_token" not in new
    assert login(client, email, recovery).status_code == 403
    assert (
        "access_token"
        in login(
            client, email, pyotp.TOTP(new["secret"]).now(), new["challenge"]
        ).json()
    )
    assert client.get("/auth/me", headers=headers).status_code == 401

    assert login(client, email).status_code == 403


def test_logout_and_throttle(client):
    email = "test@example.test"
    setup = login(client, email, mail(client, email)).json()
    r = login(client, email, pyotp.TOTP(setup["secret"]).now(), setup["challenge"])
    headers = {"Authorization": "Bearer " + r.json()["access_token"]}
    assert client.post("/auth/logout", headers=headers).status_code == 200
    assert client.get("/auth/me", headers=headers).status_code == 401
    for _ in range(11):
        r = client.post("/auth/login", data={"username": email, "password": "bad"})
    assert r.status_code == 429
    assert client.get("/docs").status_code == 404


def test_backup_key(client, tmp_path, monkeypatch):
    old = mfa.cipher()
    key = tmp_path / "authenticator.key"
    backup = tmp_path / "backup"
    key.rename(backup)
    encrypted = old.encrypt(b"verified")
    assert mfa.cipher().decrypt(encrypted) == b"verified"
    monkeypatch.setattr(mfa.settings, "auth_key_backup", str(backup))
    assert mfa.cipher().decrypt(encrypted) == b"verified"


def test_weak_password_and_missing_email_code(client):
    body = dict(
        email="new@example.test",
        name="Test",
        role="borrower",
        password="12345678",
        email_code="00000000",
    )
    assert client.post("/auth/register", json=body).status_code == 422
    body["password"] = "new-test-password"
    assert client.post("/auth/register", json=body).status_code == 403


def test_password_reset_needs_both_and_invalidates_existing_session(client):
    email="test@example.test"
    enrollment=login(client,email,mail(client,email)).json()
    totp=pyotp.TOTP(enrollment["secret"])
    token=login(client,email,totp.now(),enrollment["challenge"]).json()["access_token"]
    assert client.post("/auth/reset-code",json={"email":email}).status_code==200
    code=(mfa.LOCAL/"mail"/(mfa.digest(email)+".txt")).read_text()
    body=dict(email=email,code=code,otp=totp.at(mfa.time.time()+30),password="reset-example-password")
    assert client.post("/auth/reset",json=body).status_code==200
    assert client.get("/auth/me",headers={"Authorization":"Bearer "+token}).status_code==401
    assert client.post("/auth/reset",json=body).status_code==403
    assert login(client,email).status_code==401


def test_expired_or_revoked_credential(monkeypatch):
    from app import identity
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    key=Ed25519PrivateKey.generate()
    monkeypatch.setattr(identity.settings,"issuer_public_key",key.public_key().public_bytes_raw().hex())
    user=User(id=1,role="borrower",name="Example",email="one@example.test",
              credential=identity.credential(),subject_ref="synthetic")
    proof=key.sign(identity.claim(user).encode()).hex()
    assert identity.valid(user,proof)
    user.credential["revoked"]=True
    assert not identity.valid(user,proof)
    user.credential.update(revoked=False,expires=1)
    expired=key.sign(identity.claim(user).encode()).hex()
    assert not identity.valid(user,expired)


def test_smtp_registration(client, monkeypatch):
    import re
    from unittest.mock import MagicMock
    from app import verification

    smtp = MagicMock()
    monkeypatch.setattr(verification.smtplib, "SMTP", smtp)
    for key, value in dict(
        smtp_host="smtp.gmail.com", smtp_port=587,
        smtp_user="sender@example.org", smtp_from="sender@example.org",
        smtp_password="abcd efgh ijkl mno",
    ).items():
        monkeypatch.setattr(verification.settings, key, value)
    address = {"email": "sample@example.org"}
    assert client.post("/auth/email-code", json=address).status_code == 503
    smtp.assert_not_called()
    monkeypatch.setattr(verification.settings, "smtp_password", "abcd efgh ijkl mnop")
    response = client.post("/auth/email-code", json=address)
    assert response.json() == {"sent": True}
    server = smtp.return_value.__enter__.return_value
    server.starttls.assert_called_once()
    server.login.assert_called_once_with("sender@example.org", "abcdefghijklmnop")
    message = server.send_message.call_args.args[0]
    assert message["To"] == address["email"]
    code = re.search(r"\b[0-9]{8}\b", message.get_content()).group()
    body = dict(**address, email_code=code, role="admin", name="Demo", password="test-password")
    assert client.post("/auth/register", json=body).status_code == 422
    body["role"] = "lender"
    result = client.post("/auth/register", json=body)
    assert result.status_code == 201
    assert result.json()["kyc_verified"] is False
    assert client.post("/auth/register", json=body).status_code == 403
