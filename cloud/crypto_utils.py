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

EDGE_PUB_DIR = Path(os.environ.get("EDGE_PUB_DIR", "/app/edge_public_keys"))

# Chiavi pubbliche del nodo Edge fidato (solo verifica)
EDGE_ECDSA_PUB = serialization.load_pem_public_key(
    (EDGE_PUB_DIR / "ecdsa_public.pem").read_bytes()
)
EDGE_MLDSA_PUB = (EDGE_PUB_DIR / "mldsa_public.key").read_bytes()

# Chiavi del backend Cloud (usate solo per la baseline 2-Tier /process-direct)
CLOUD_ECDSA_PRIV = ec.generate_private_key(ec.SECP256R1())
CLOUD_ECDSA_PUB_PEM = CLOUD_ECDSA_PRIV.public_key().public_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PublicFormat.SubjectPublicKeyInfo,
).decode("utf-8")
CLOUD_MLDSA_PUB, CLOUD_MLDSA_PRIV = ML_DSA_44.keygen()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonicalize_manifest(manifest: dict) -> bytes:
    return json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")


def verify_edge_manifest(manifest: dict, signature_b64: str, algorithm: str):
    payload = canonicalize_manifest(manifest)
    sig = base64.b64decode(signature_b64)
    alg = algorithm.upper()
    t0 = time.perf_counter()

    if alg == "ECDSA":
        try:
            EDGE_ECDSA_PUB.verify(sig, payload, ec.ECDSA(hashes.SHA256()))
            valid = True
        except InvalidSignature:
            valid = False
    elif alg == "ML-DSA-44":
        valid = bool(ML_DSA_44.verify(EDGE_MLDSA_PUB, payload, sig))
    else:
        raise ValueError(f"Algoritmo non supportato: {algorithm}")

    verify_ms = round((time.perf_counter() - t0) * 1000, 3)
    return valid, verify_ms


def sign_cloud_manifest(manifest: dict, algorithm: str):
    payload = canonicalize_manifest(manifest)
    alg = algorithm.upper()
    t0 = time.perf_counter()

    if alg == "ECDSA":
        sig = CLOUD_ECDSA_PRIV.sign(payload, ec.ECDSA(hashes.SHA256()))
    elif alg == "ML-DSA-44":
        sig = ML_DSA_44.sign(CLOUD_MLDSA_PRIV, payload)
    else:
        raise ValueError(f"Algoritmo non supportato: {algorithm}")

    sign_ms = round((time.perf_counter() - t0) * 1000, 3)
    return base64.b64encode(sig).decode("utf-8"), len(sig), sign_ms


def get_public_keys():
    return {
        "edge": {
            "ECDSA": (EDGE_PUB_DIR / "ecdsa_public.pem").read_text(),
            "ML-DSA-44": base64.b64encode(EDGE_MLDSA_PUB).decode("utf-8"),
        },
        "cloud_baseline": {
            "ECDSA": CLOUD_ECDSA_PUB_PEM,
            "ML-DSA-44": base64.b64encode(CLOUD_MLDSA_PUB).decode("utf-8"),
        },
    }