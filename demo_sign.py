"""Disposable client keys for synthetic API tests."""

from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives import serialization, hashes


def signature(loan, role):
    digest = loan["agreement"]["sha256"]
    msg = f"Credence/v1/{loan['id']}/{role}/{loan[role + '_id']}/{digest}"
    key = ec.generate_private_key(ec.SECP256R1())
    r, s = utils.decode_dss_signature(key.sign(msg.encode(), ec.ECDSA(hashes.SHA256())))
    public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return {"digest": digest, "key": public.hex(), "signature": f"{r:064x}{s:064x}"}
