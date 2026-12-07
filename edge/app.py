import base64
import json
import os
import time
import uuid
from datetime import datetime, timezone

import requests
from flask import Flask, jsonify, request

from crypto_utils import get_public_keys, sha256_hex, sign_manifest, verify_manifest
from redaction import redact_image

app = Flask(__name__)
EDGE_ID = os.environ.get("EDGE_ID", "edge-local-01")
CLOUD_URL = os.environ.get("CLOUD_URL", "").rstrip("/")


@app.route("/health", methods=["GET"])
def health():
    """Health check endpoint exposing Edge node identity and upstream Cloud URL."""
    return jsonify(
        {
            "status": "ok",
            "tier": "edge",
            "edge_id": EDGE_ID,
            "cloud_url": CLOUD_URL or None,
        }
    )


@app.route("/public-keys", methods=["GET"])
def public_keys():
    """Returns the Edge node's public keys for signature verification."""
    return jsonify({"edge_id": EDGE_ID, "public_keys": get_public_keys()})


@app.route("/process", methods=["POST"])
def process_image():
    """
    3-Tier Edge processing endpoint:
      1. Redacts sensitive regions (faces) locally and discards the raw image.
      2. Builds and signs a cryptographic manifest (ML-DSA-44 or ECDSA P-256).
      3. Forwards the redacted image and signature to the Cloud Run verifier.
    """
    t_start = time.perf_counter()

    if "image" not in request.files:
        return jsonify({"error": "Missing 'image' field"}), 400

    image_bytes = request.files["image"].read()
    if not image_bytes:
        return jsonify({"error": "Uploaded image is empty"}), 400

    uid = request.form.get("uid", "test-user")
    algorithm = request.form.get("algorithm", "ML-DSA-44")
    forward_to_cloud = request.form.get("forward_to_cloud", "true").lower() == "true"

    raw_meta = request.form.get("metadata", "{}")
    try:
        device_metadata = json.loads(raw_meta)
    except json.JSONDecodeError:
        return jsonify({"error": "Field 'metadata' is not valid JSON"}), 400

    # 1. Local privacy redaction (OpenCV YuNet) and immediate disposal of raw image bytes
    orig_size = len(image_bytes)
    orig_hash = sha256_hex(image_bytes)
    try:
        redacted_bytes, bboxes, cv_ms = redact_image(image_bytes)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    finally:
        del image_bytes

    # 2. Build authenticated manifest and compute digital signature (Hash-then-Sign)
    redacted_hash = sha256_hex(redacted_bytes)
    capture_id = str(uuid.uuid4())
    manifest = {
        "capture_id": capture_id,
        "edge_id": EDGE_ID,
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

    sig_b64, sig_bytes, sign_ms = sign_manifest(manifest, algorithm)
    edge_only_ms = round((time.perf_counter() - t_start) * 1000, 3)

    edge_metrics = {
        "orig_bytes": orig_size,
        "redacted_bytes": len(redacted_bytes),
        "bandwidth_saved_pct": round((1 - len(redacted_bytes) / orig_size) * 100, 2),
        "signature_bytes": sig_bytes,
        "cv_ms": cv_ms,
        "sign_ms": sign_ms,
        "total_edge_ms": edge_only_ms,
    }

    # 3. Forward redacted payload and signature to Cloud Run (/verify-and-store)
    cloud_result = None
    edge_to_cloud_ms = None

    if CLOUD_URL and forward_to_cloud:
        t_fwd = time.perf_counter()
        try:
            resp = requests.post(
                f"{CLOUD_URL}/verify-and-store",
                files={"image": (f"{capture_id}.jpg", redacted_bytes, "image/jpeg")},
                data={
                    "uid": uid,
                    "manifest": json.dumps(manifest),
                    "signature_b64": sig_b64,
                    "edge_metrics": json.dumps(edge_metrics),
                },
                timeout=30,
            )
            edge_to_cloud_ms = round((time.perf_counter() - t_fwd) * 1000, 3)
            if resp.status_code != 200:
                return (
                    jsonify(
                        {
                            "error": "Cloud verification or storage failed",
                            "cloud_status": resp.status_code,
                            "cloud_body": resp.text,
                        }
                    ),
                    502,
                )
            cloud_result = resp.json()
        except requests.RequestException as exc:
            return jsonify({"error": f"Failed to reach Cloud backend: {exc}"}), 502

    total_pipeline_ms = round((time.perf_counter() - t_start) * 1000, 3)

    return jsonify(
        {
            "capture_id": capture_id,
            "status": cloud_result["status"] if cloud_result else "signed_local_only",
            "storage_path": cloud_result.get("storage_path") if cloud_result else None,
            "manifest": manifest,
            "signature_b64": sig_b64,
            "redacted_image_b64": base64.b64encode(redacted_bytes).decode("utf-8"),
            "metrics": {
                **edge_metrics,
                "edge_to_cloud_ms": edge_to_cloud_ms,
                "cloud_metrics": cloud_result.get("metrics") if cloud_result else None,
                "total_pipeline_ms": total_pipeline_ms,
            },
        }
    )


@app.route("/verify", methods=["POST"])
def verify_local():
    """Local verification helper to check image integrity and manifest signature."""
    data = request.get_json(force=True)
    manifest = data["manifest"]
    sig_b64 = data["signature_b64"]
    img_bytes = base64.b64decode(data["redacted_image_b64"])

    hash_ok = sha256_hex(img_bytes) == manifest.get("sha256_redacted")
    sig_ok, verify_ms = verify_manifest(manifest, sig_b64, manifest["algorithm"])

    return jsonify(
        {
            "status": "verified" if (hash_ok and sig_ok) else "tampered",
            "hash_match": hash_ok,
            "signature_valid": sig_ok,
            "verify_ms": verify_ms,
        }
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))