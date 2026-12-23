"""Optional ed25519 signing of receipts."""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import model


def _key_path() -> Path:
    base = Path(os.environ.get("RECEIPTS_KEY_DIR", "")) if os.environ.get("RECEIPTS_KEY_DIR") else Path.home() / ".config" / "receipts"
    base.mkdir(parents=True, exist_ok=True)
    return base / "ed25519.pem"


def load_or_create_key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization

    p = _key_path()
    if p.exists():
        return serialization.load_pem_private_key(p.read_bytes(), password=None)
    key = Ed25519PrivateKey.generate()
    p.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    os.chmod(p, 0o600)
    return key


def _payload(receipt: dict) -> bytes:
    body = {k: v for k, v in receipt.items() if k != "sig"}
    return model.canonical_json(body).encode("utf-8")


def sign_receipt(receipt: dict) -> str:
    import base64

    key = load_or_create_key()
    sig = key.sign(_payload(receipt))
    return "ed25519:" + base64.b64encode(sig).decode("ascii")


def verify_receipt_sig(receipt: dict) -> bool:
    import base64
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    sig = receipt.get("sig") or ""
    if not sig.startswith("ed25519:"):
        return False
    key = load_or_create_key()
    pub = Ed25519PublicKey.from_public_bytes(key.public_key().public_bytes_raw())
    try:
        pub.verify(base64.b64decode(sig.split(":", 1)[1]), _payload(receipt))
        return True
    except Exception:
        return False
