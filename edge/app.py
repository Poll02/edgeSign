import base64
import json
import os
import time
import uuid
from datetime import datetime, timezone

from flask import Flask, jsonify, request

from crypto_utils import get_public_keys, sha256_hex, sign_manifest, verify_manifest
from redaction import redact_image

app = Flask(__name__)
EDGE_ID = os.environ.get("EDGE_ID", "edge-local-01")


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "tier": "edge", "edge_id": EDGE_ID})


@app.route("/public-keys", methods=["GET"])
def public_keys():
    return jsonify({"edge_id": EDGE_ID, "public_keys": get_public_keys()})


@app.route("/process", methods=["POST"])
def process_image():
    t_start = time.perf_counter()

    if "image" not in request.files:
        return jsonify({"error": "Campo 'image' mancante"}), 400

    image_bytes = request.files["image"].read()
    algorithm = request.form.get("algorithm", "ML-DSA-44")
    raw_meta = request.form.get("metadata", "{}")
    try:
        device_metadata = json.loads(raw_meta)
    except json.JSONDecodeError:
        return jsonify({"error": "Campo 'metadata' non è un JSON valido"}), 400

    # 1. Redazione locale (OpenCV) + eliminazione riferimento all'originale
    orig_size = len(image_bytes)
    orig_hash = sha256_hex(image_bytes)
    redacted_bytes, bboxes, cv_ms = redact_image(image_bytes)
    del image_bytes  # L'originale non lascia la RAM dell'Edge

    # 2. Costruzione manifest + firma digitale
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
    total_edge_ms = round((time.perf_counter() - t_start) * 1000, 3)

    return jsonify(
        {
            "capture_id": capture_id,
            "manifest": manifest,
            "signature_b64": sig_b64,
            "redacted_image_b64": base64.b64encode(redacted_bytes).decode("utf-8"),
            "metrics": {
                "orig_bytes": orig_size,
                "redacted_bytes": len(redacted_bytes),
                "bandwidth_saved_pct": round((1 - len(redacted_bytes) / orig_size) * 100, 2),
                "signature_bytes": sig_bytes,
                "cv_ms": cv_ms,
                "sign_ms": sign_ms,
                "total_edge_ms": total_edge_ms,
            },
        }
    )


@app.route("/verify", methods=["POST"])
def verify_local():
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