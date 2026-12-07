"""Adversarial security test suite for EdgeSign 3-Tier provenance & anti-replay.

Requests genuine signed bundles from the local Edge node (with
forward_to_cloud=false), then sends tampered or replayed payloads directly to
the Cloud /verify-and-store endpoint for both ML-DSA-44 and ECDSA.

Usage:
    python3 tests/test_security.py
    pytest tests/test_security.py

Environment variables:
    EDGE_URL    Base URL of local Edge node (default: http://127.0.0.1:5001)
    CLOUD_URL   Base URL of Cloud verifier (default: https://edgesign-cloud-256095182162.europe-west1.run.app)
    TEST_IMAGE  Path to test JPEG image (default: edge/test.jpg)
"""

import base64
import copy
import hashlib
import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

REPO_ROOT = Path(__file__).resolve().parent.parent
EDGE_URL = os.environ.get("EDGE_URL", "http://127.0.0.1:5001").rstrip("/")
CLOUD_URL = os.environ.get(
    "CLOUD_URL", "https://edgesign-cloud-256095182162.europe-west1.run.app"
).rstrip("/")
TEST_IMAGE = Path(os.environ.get("TEST_IMAGE", str(REPO_ROOT / "edge" / "test.jpg")))
ALGORITHMS = ("ML-DSA-44", "ECDSA")
REQUEST_TIMEOUT_SEC = 30


def _flip_one_bit(data: bytes) -> bytes:
    """Flip a single bit near the middle of a non-empty byte buffer."""
    if not data:
        raise ValueError("Cannot flip a bit in an empty byte buffer")
    mutated = bytearray(data)
    idx = len(mutated) // 2
    mutated[idx] ^= 0x01
    return bytes(mutated)


class EdgeSignAdversarialSecurityTest(unittest.TestCase):
    """End-to-end adversarial tests against /verify-and-store."""

    @classmethod
    def setUpClass(cls):
        if not TEST_IMAGE.is_file():
            raise RuntimeError(f"Test image not found: {TEST_IMAGE}")
        cls.raw_image_bytes = TEST_IMAGE.read_bytes()

    def _fetch_signed_bundle(self, algorithm: str) -> dict:
        """Obtain a fresh, genuinely signed bundle from the local Edge node."""
        resp = requests.post(
            f"{EDGE_URL}/process",
            files={"image": (TEST_IMAGE.name, self.raw_image_bytes, "image/jpeg")},
            data={
                "uid": "security-test",
                "algorithm": algorithm,
                "forward_to_cloud": "false",
                "metadata": json.dumps({"pitch": 12.5, "yaw": -3.2}),
            },
            timeout=REQUEST_TIMEOUT_SEC,
        )
        self.assertEqual(
            resp.status_code,
            200,
            f"Edge /process failed for {algorithm}: {resp.status_code} {resp.text}",
        )
        body = resp.json()
        return {
            "image_bytes": base64.b64decode(body["redacted_image_b64"]),
            "manifest": body["manifest"],
            "signature_b64": body["signature_b64"],
            "edge_metrics": {
                "orig_bytes": body["metrics"]["orig_bytes"],
                "redacted_bytes": body["metrics"]["redacted_bytes"],
                "bandwidth_saved_pct": body["metrics"]["bandwidth_saved_pct"],
                "signature_bytes": body["metrics"]["signature_bytes"],
                "cv_ms": body["metrics"]["cv_ms"],
                "sign_ms": body["metrics"]["sign_ms"],
                "total_edge_ms": body["metrics"]["total_edge_ms"],
            },
        }

    def _post_to_cloud(self, bundle: dict, uid: str = "security-test") -> requests.Response:
        """Send a bundle directly to Cloud /verify-and-store."""
        capture_id = bundle["manifest"].get("capture_id", "unknown")
        return requests.post(
            f"{CLOUD_URL}/verify-and-store",
            files={"image": (f"{capture_id}.jpg", bundle["image_bytes"], "image/jpeg")},
            data={
                "uid": uid,
                "manifest": json.dumps(bundle["manifest"]),
                "signature_b64": bundle["signature_b64"],
                "edge_metrics": json.dumps(bundle["edge_metrics"]),
            },
            timeout=REQUEST_TIMEOUT_SEC,
        )

    def test_01_one_bit_flip_in_image_bytes_rejected(self):
        for alg in ALGORITHMS:
            with self.subTest(algorithm=alg):
                bundle = self._fetch_signed_bundle(alg)
                bundle["image_bytes"] = _flip_one_bit(bundle["image_bytes"])
                resp = self._post_to_cloud(bundle)
                self.assertIn(resp.status_code, (400, 403), resp.text)

    def test_02_altered_device_metadata_pitch_rejected(self):
        for alg in ALGORITHMS:
            with self.subTest(algorithm=alg):
                bundle = self._fetch_signed_bundle(alg)
                tampered_manifest = copy.deepcopy(bundle["manifest"])
                tampered_manifest.setdefault("device_metadata", {})["pitch"] = 99.9
                bundle["manifest"] = tampered_manifest
                resp = self._post_to_cloud(bundle)
                self.assertIn(resp.status_code, (400, 403), resp.text)

    def test_03_tampered_image_with_recomputed_hash_and_original_sig_rejected(self):
        for alg in ALGORITHMS:
            with self.subTest(algorithm=alg):
                bundle = self._fetch_signed_bundle(alg)
                tampered_image = _flip_one_bit(bundle["image_bytes"])
                tampered_manifest = copy.deepcopy(bundle["manifest"])
                tampered_manifest["sha256_redacted"] = hashlib.sha256(
                    tampered_image
                ).hexdigest()
                bundle["image_bytes"] = tampered_image
                bundle["manifest"] = tampered_manifest
                resp = self._post_to_cloud(bundle)
                self.assertIn(resp.status_code, (400, 403), resp.text)

    def test_04_one_bit_flip_in_signature_rejected(self):
        for alg in ALGORITHMS:
            with self.subTest(algorithm=alg):
                bundle = self._fetch_signed_bundle(alg)
                raw_sig = base64.b64decode(bundle["signature_b64"])
                bundle["signature_b64"] = base64.b64encode(_flip_one_bit(raw_sig)).decode(
                    "utf-8"
                )
                resp = self._post_to_cloud(bundle)
                self.assertIn(resp.status_code, (400, 403), resp.text)

    def test_05_stale_timestamp_over_5_min_rejected_with_403(self):
        for alg in ALGORITHMS:
            with self.subTest(algorithm=alg):
                bundle = self._fetch_signed_bundle(alg)
                stale_manifest = copy.deepcopy(bundle["manifest"])
                stale_manifest["timestamp_utc"] = (
                    datetime.now(timezone.utc) - timedelta(minutes=6)
                ).isoformat()
                bundle["manifest"] = stale_manifest
                resp = self._post_to_cloud(bundle)
                self.assertEqual(resp.status_code, 403, resp.text)

    def test_06_valid_upload_then_immediate_replay_returns_200_then_409(self):
        for alg in ALGORITHMS:
            with self.subTest(algorithm=alg):
                bundle = self._fetch_signed_bundle(alg)
                first_resp = self._post_to_cloud(bundle)
                self.assertEqual(first_resp.status_code, 200, first_resp.text)
                self.assertEqual(first_resp.json().get("status"), "verified")

                replay_resp = self._post_to_cloud(bundle)
                self.assertEqual(replay_resp.status_code, 409, replay_resp.text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
