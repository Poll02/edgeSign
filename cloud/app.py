import json
import os
import time
import uuid
from datetime import datetime, timezone

from flask import Flask, jsonify, request

from crypto_utils import (
    get_public_keys,
    sha256_hex,
    sign_cloud_manifest,
    verify_edge_manifest,
)
from firebase_client import store_capture
from redaction import redact_image

app = Flask(__name__)


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "tier": "cloud"})


@app.route("/public-keys", methods=["GET"])
def public_keys():
    return jsonify(get_public_keys())


@app.route("/verify-and-store", methods=["POST"])
def verify_and_store():
    """Endpoint 3-Tier (Edge -> Cloud): verifica hash e firma dell'Edge, poi salva su Firebase."""
    t_start = time.perf_counter()

    if "image" not in request.files:
        return jsonify({"error": "Campo 'image' mancante"}), 400

    image_bytes = request.files["image"].read()
    uid = request.form.get("uid", "test-user")
    signature_b64 = request.form.get("signature_b64", "")

    try:
        manifest = json.loads(request.form.get("manifest", "{}"))
        edge_metrics = json.loads(request.form.get("edge_metrics", "{}"))
    except json.JSONDecodeError:
        return jsonify({"error": "JSON non valido in 'manifest' o 'edge_metrics'"}), 400

    algorithm = manifest.get("algorithm", "ML-DSA-44")
    capture_id = manifest.get("capture_id", str(uuid.uuid4()))

    # 1. Verifica integrità immagine (SHA-256)
    computed_hash = sha256_hex(image_bytes)
    hash_ok = computed_hash == manifest.get("sha256_redacted")

    # 2. Verifica firma digitale con chiave pubblica dell'Edge
    sig_ok, verify_ms = verify_edge_manifest(manifest, signature_b64, algorithm)

    if not (hash_ok and sig_ok):
        return (
            jsonify(
                {
                    "status": "tampered",
                    "hash_match": hash_ok,
                    "signature_valid": sig_ok,
                    "verify_ms": verify_ms,
                }
            ),
            400,
        )

    # 3. Salvataggio su Firebase Storage + Realtime Database
    record = {
        "capture_id": capture_id,
        "mode": "edge",
        "status": "verified",
        "algorithm": algorithm,
        "manifest": manifest,
        "signature_b64": signature_b64,
        "metrics": {
            "edge": edge_metrics,
            "cloud_verify_ms": verify_ms,
        },
        "stored_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    storage_path, firebase_ms = store_capture(uid, capture_id, image_bytes, record)
    total_cloud_ms = round((time.perf_counter() - t_start) * 1000, 3)

    return jsonify(
        {
            "capture_id": capture_id,
            "status": "verified",
            "storage_path": storage_path,
            "metrics": {
                "verify_ms": verify_ms,
                "firebase_ms": firebase_ms,
                "total_cloud_ms": total_cloud_ms,
            },
        }
    )


@app.route("/process-direct", methods=["POST"])
def process_direct():
    """Endpoint 2-Tier (Mobile -> Cloud baseline): fa OpenCV + firma direttamente sul Cloud."""
    t_start = time.perf_counter()

    if "image" not in request.files:
        return jsonify({"error": "Campo 'image' mancante"}), 400

    image_bytes = request.files["image"].read()
    uid = request.form.get("uid", "test-user")
    algorithm = request.form.get("algorithm", "ML-DSA-44")

    try:
        device_metadata = json.loads(request.form.get("metadata", "{}"))
    except json.JSONDecodeError:
        return jsonify({"error": "Campo 'metadata' non è un JSON valido"}), 400

    orig_size = len(image_bytes)
    orig_hash = sha256_hex(image_bytes)

    # 1. Redazione OpenCV sul Cloud
    redacted_bytes, bboxes, cv_ms = redact_image(image_bytes)
    redacted_hash = sha256_hex(redacted_bytes)

    # 2. Manifest + firma con chiave Cloud
    capture_id = str(uuid.uuid4())
    manifest = {
        "capture_id": capture_id,
        "edge_id": "cloud-direct",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "algorithm": algorithm.upper(),
        "sha256_redacted": redacted_hash,
        "sha256_original_commitment": orig_hash,
        "redaction": {
            "faces_blurred": len(bboxes),
            "bboxes": bboxes,
        },
        "device_metadata": device_metadata,
    }
    sig_b64, sig_bytes, sign_ms = sign_cloud_manifest(manifest, algorithm)

    # 3. Salvataggio su Firebase
    record = {
        "capture_id": capture_id,
        "mode": "cloud-direct",
        "status": "verified",
        "algorithm": algorithm.upper(),
        "manifest": manifest,
        "signature_b64": sig_b64,
        "metrics": {
            "orig_bytes": orig_size,
            "redacted_bytes": len(redacted_bytes),
            "signature_bytes": sig_bytes,
            "cv_ms": cv_ms,
            "sign_ms": sign_ms,
        },
        "stored_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    storage_path, firebase_ms = store_capture(uid, capture_id, redacted_bytes, record)
    total_cloud_ms = round((time.perf_counter() - t_start) * 1000, 3)

    return jsonify(
        {
            "capture_id": capture_id,
            "status": "verified",
            "storage_path": storage_path,
            "manifest": manifest,
            "signature_b64": sig_b64,
            "metrics": {
                "orig_bytes": orig_size,
                "redacted_bytes": len(redacted_bytes),
                "signature_bytes": sig_bytes,
                "cv_ms": cv_ms,
                "sign_ms": sign_ms,
                "firebase_ms": firebase_ms,
                "total_cloud_ms": total_cloud_ms,
            },
        }
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))