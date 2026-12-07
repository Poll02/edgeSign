import binascii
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
from firebase_client import claim_capture_id, store_capture
from redaction import redact_image

app = Flask(__name__)
MAX_MANIFEST_AGE_SEC = int(os.environ.get("MAX_MANIFEST_AGE_SEC", "300"))


def _validate_manifest_freshness(manifest: dict):
    """Validate capture_id UUID format and timestamp_utc freshness window."""
    raw_capture_id = manifest.get("capture_id")
    if not isinstance(raw_capture_id, str) or not raw_capture_id.strip():
        return None, ({"status": "rejected", "error": "Missing or invalid 'capture_id'"}, 403)

    try:
        capture_id = str(uuid.UUID(raw_capture_id))
    except ValueError:
        return None, ({"status": "rejected", "error": "Invalid 'capture_id' UUID format"}, 403)

    raw_timestamp = manifest.get("timestamp_utc")
    if not isinstance(raw_timestamp, str) or not raw_timestamp.strip():
        return None, ({"status": "rejected", "error": "Missing or invalid 'timestamp_utc'"}, 403)

    try:
        manifest_ts = datetime.fromisoformat(raw_timestamp)
    except ValueError:
        return None, ({"status": "rejected", "error": "Invalid 'timestamp_utc' ISO-8601 format"}, 403)

    if manifest_ts.tzinfo is None:
        return None, (
            {"status": "rejected", "error": "Manifest 'timestamp_utc' must include timezone"},
            403,
        )

    age_seconds = abs((datetime.now(timezone.utc) - manifest_ts).total_seconds())
    if age_seconds > MAX_MANIFEST_AGE_SEC:
        return None, (
            {
                "status": "rejected",
                "error": "Manifest timestamp outside freshness window",
                "age_seconds": round(age_seconds, 3),
                "max_age_seconds": MAX_MANIFEST_AGE_SEC,
            },
            403,
        )

    return capture_id, None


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

    if not isinstance(manifest, dict) or not isinstance(edge_metrics, dict):
        return jsonify({"error": "'manifest' and 'edge_metrics' must be JSON objects"}), 400

    # 1. Anti-replay freshness checks before cryptographic verification
    capture_id, rejection = _validate_manifest_freshness(manifest)
    if rejection is not None:
        body, status_code = rejection
        return jsonify(body), status_code

    algorithm = manifest.get("algorithm", "ML-DSA-44")

    # 2. Verify redacted image integrity (SHA-256)
    computed_hash = sha256_hex(image_bytes)
    hash_ok = computed_hash == manifest.get("sha256_redacted")

    # 3. Verify Edge digital signature
    try:
        sig_ok, verify_ms = verify_edge_manifest(manifest, signature_b64, algorithm)
    except (ValueError, binascii.Error, AttributeError):
        sig_ok, verify_ms = False, 0.0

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

    # 4. Atomically claim capture_id in Firebase RTDB before Storage upload
    if not claim_capture_id(capture_id, uid):
        return (
            jsonify(
                {
                    "status": "replay",
                    "capture_id": capture_id,
                    "error": "Capture ID already used",
                }
            ),
            409,
        )

    # 5. Save to Firebase Storage + Realtime Database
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