import base64
import hashlib
import json
import os
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from dilithium_py.ml_dsa import ML_DSA_44

KEYS_DIR = Path(os.environ.get("KEYS_DIR", "/app/keys"))
KEYS_DIR.mkdir(parents=True, exist_ok=True)


def _load_or_create_ecdsa():
    priv_path = KEYS_DIR / "ecdsa_private.pem"
    pub_path = KEYS_DIR / "ecdsa_public.pem"

    if priv_path.exists() and pub_path.exists():
        priv = serialization.load_pem_private_key(priv_path.read_bytes(), password=None)
        pub_pem = pub_path.read_text()
        return priv, pub_pem

    priv = ec.generate_private_key(ec.SECP256R1())
    priv_pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    pub_pem = priv.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    priv_path.write_bytes(priv_pem)
    pub_path.write_bytes(pub_pem)
    return priv, pub_pem.decode("utf-8")


def _load_or_create_mldsa():
    priv_path = KEYS_DIR / "mldsa_private.key"
    pub_path = KEYS_DIR / "mldsa_public.key"

    if priv_path.exists() and pub_path.exists():
        return pub_path.read_bytes(), priv_path.read_bytes()

    pk, sk = ML_DSA_44.keygen()
    pub_path.write_bytes(pk)
    priv_path.write_bytes(sk)
    return pk, sk


ECDSA_PRIV, ECDSA_PUB_PEM = _load_or_create_ecdsa()
MLDSA_PUB, MLDSA_PRIV = _load_or_create_mldsa()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonicalize_manifest(manifest: dict) -> bytes:
    return json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign_manifest(manifest: dict, algorithm: str):
    payload = canonicalize_manifest(manifest)
    alg = algorithm.upper()
    t0 = time.perf_counter()

    if alg == "ECDSA":
        sig = ECDSA_PRIV.sign(payload, ec.ECDSA(hashes.SHA256()))
    elif alg == "ML-DSA-44":
        sig = ML_DSA_44.sign(MLDSA_PRIV, payload)
    else:
        raise ValueError(f"Algoritmo non supportato: {algorithm}")

    sign_ms = round((time.perf_counter() - t0) * 1000, 3)
    return base64.b64encode(sig).decode("utf-8"), len(sig), sign_ms


def verify_manifest(manifest: dict, signature_b64: str, algorithm: str):
    payload = canonicalize_manifest(manifest)
    sig = base64.b64decode(signature_b64)
    alg = algorithm.upper()
    t0 = time.perf_counter()

    if alg == "ECDSA":
        try:
            ECDSA_PRIV.public_key().verify(sig, payload, ec.ECDSA(hashes.SHA256()))
            valid = True
        except InvalidSignature:
            valid = False
    elif alg == "ML-DSA-44":
        valid = bool(ML_DSA_44.verify(MLDSA_PUB, payload, sig))
    else:
        raise ValueError(f"Algoritmo non supportato: {algorithm}")

    verify_ms = round((time.perf_counter() - t0) * 1000, 3)
    return valid, verify_ms


def get_public_keys():
    return {
        "ECDSA": ECDSA_PUB_PEM,
        "ML-DSA-44": base64.b64encode(MLDSA_PUB).decode("utf-8"),
    }