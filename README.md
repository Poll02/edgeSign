# EdgeSign

![Kotlin](https://img.shields.io/badge/Android-Kotlin%20%2B%20Compose-7F52FF?logo=kotlin&logoColor=white)
![Python](https://img.shields.io/badge/Backend-Python%203.12%20%2F%20Flask-3776AB?logo=python&logoColor=white)
![Docker](https://img.shields.io/badge/Edge-Docker-2496ED?logo=docker&logoColor=white)
![Google Cloud Run](https://img.shields.io/badge/Cloud-Google%20Cloud%20Run-4285F4?logo=googlecloud&logoColor=white)
![Firebase](https://img.shields.io/badge/Storage-Firebase-FFCA28?logo=firebase&logoColor=black)
![PQC](https://img.shields.io/badge/Crypto-ML--DSA--44%20(FIPS%20204)%20%7C%20ECDSA%20P--256-0A7E07)

**EdgeSign** is a 3-tier, privacy-preserving media capture and cryptographic provenance system. Sensitive visual content (faces) is redacted locally on a trusted **Edge node** before leaving the local network, then authenticated with **post-quantum digital signatures (ML-DSA-44)** or classical **ECDSA (P-256)** and verified on a serverless **Cloud Run** backend before storage in **Firebase**. The edge node only guarantees that the output image is exactly the redaction of the clear image he receives. Guaranteeing exact provenance (e.g. from a physical camera, place or time) is an harder problem that is out of the scope of this project.

> **Academic Context:** Developed as a project for the **[Mobile, Edge and Cloud Computing](https://corsidilaurea.uniroma1.it/en/corso/2024/33515/insegnamento/10620854)** course (M.Sc. in *Engineering in Computer Science*) at **Sapienza University of Rome** ([course page](https://sites.google.com/a/uniroma1.it/roberto-beraldi/teaching/mobile-applications-and-cloud-computing)).

The repository also includes a **2-tier direct-to-cloud baseline** to benchmark end-to-end latency, bandwidth savings, and post-quantum cryptographic overhead against the 3-tier architecture.

The project is 

---

## Architecture

```text
                        ┌──────────────────────────────────────────────┐
                        │            3-Tier Privacy Pipeline           │
                        └──────────────────────────────────────────────┘

┌──────────────────────┐       ┌───────────────────────────────┐       ┌──────────────────────────────┐
│   Tier 1: Android    │ HTTP  │      Tier 2: Edge Node        │ HTTPS │     Tier 3: Cloud Run        │
│   (Kotlin/Compose)   │──────▶│      (Docker / Flask)         │──────▶│      (europe-west1)          │
│                      │  raw  │ 1. OpenCV face blur + resize  │ blur  │ 1. Verify Edge signature     │
│ • Camera / Gallery   │ img + │ 2. Hash-then-Sign (EUF-CMA):  │ img + │    (ML-DSA-44 / ECDSA)       │
│ • Pitch/Yaw sensors  │ meta  │    ML-DSA-44 or ECDSA P-256   │ sig   │ 2. Upload to Firebase Storage│
│ • Mode/Algo switch   │       │ 3. Forward signed payload     │       │ 3. Log metadata to RTDB      │
└──────────────────────┘       └───────────────────────────────┘       └──────────────────────────────┘
           │                                                                          ▲
           │                      2-Tier Baseline (Direct HTTPS)                      │
           └──────────────────────────────────────────────────────────────────────────┘
                                   POST /process-direct
```

### Key Design Goals
* **Privacy at the Edge:** Unredacted images never leave the local trust boundary in 3-tier mode. OpenCV face detection, blurring, and JPEG recompression execute on the Edge node prior to cloud transmission.
* **Cryptographic Provenance (EUF-CMA):** The Edge node signs a canonical digest binding the redacted image bytes, device telemetry (`pitch`, `yaw`), user identifier, and algorithm under a Hash-then-Sign construction.
* **Post-Quantum Agility:** Seamless runtime switching between NIST **ML-DSA-44** (`dilithium-py`, FIPS 204) and classical **ECDSA (NIST P-256)** to evaluate signature size, signing time, and verification cost.
* **End-to-End Observability:** Every tier records granular timings (`cv_ms`, `sign_ms`, `edge_to_cloud_ms`, `verify_ms`, `firebase_ms`, `bandwidth_saved_pct`, and client-side E2E latency).

---

## Repository Structure

```text
edgesign/
├── android/                  # Tier 1: Android client (Kotlin, Jetpack Compose, OkHttp)
│   └── app/src/main/
│       ├── AndroidManifest.xml
│       └── java/com/edgesign/app/MainActivity.kt
├── edge/                     # Tier 2: Containerized Edge node (Flask, OpenCV, ML-DSA-44/ECDSA)
│   ├── app.py
│   ├── crypto_utils.py
│   ├── redaction.py
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── models/               # YuNet ONNX face detector
│   └── keys/                 # Local private/public keys (git-ignored)
├── cloud/                    # Tier 3: Serverless Cloud Run backend + Firebase integration
│   ├── app.py
│   ├── crypto_utils.py
│   ├── firebase_client.py
│   ├── redaction.py
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── models/               # YuNet ONNX face detector (aligned with Edge)
│   ├── edge_public_keys/     # Registered trusted Edge public keys
│   └── serviceAccountKey.json # Local Firebase Admin credentials (git-ignored)
├── tests/                    # Adversarial security & anti-replay E2E suite
│   └── test_security.py
└── benchmark/                # Phase 4 benchmarking harness, assets & charts
    ├── run_benchmark.py
    ├── assets/               # 3 calibrated image tiers (small, medium, high-res)
    └── results/              # raw_runs.csv, summary_stats.csv & charts/
```

---

## API Reference

| Tier | Endpoint | Method | Purpose |
| :--- | :--- | :--- | :--- |
| **Edge** | `/health` | `GET` | Health check returning `edge_id`, active `cloud_url`, and tier status. |
| **Edge** | `/process` | `POST` | Runs OpenCV redaction, signs redacted payload + metadata (`ML-DSA-44` or `ECDSA`), and forwards to Cloud Run. |
| **Cloud** | `/verify-and-store` | `POST` | Verifies the Edge node's signature against its registered public key and stores image + metadata in Firebase. |
| **Cloud** | `/process-direct` | `POST` | 2-tier baseline endpoint receiving raw uploads directly from the mobile client. |

---

## Getting Started

### Prerequisites
* **Docker** (or Python 3.12+ for running the Edge node natively)
* **Google Cloud SDK (`gcloud`)** & a Firebase project with Storage and Realtime Database enabled
* **Android Studio** (Kotlin DSL, Min SDK API 26+)

### 1. Edge Key Bootstrap (Fresh Setup Only)
`edge/keys/` is excluded from Git. On a fresh machine (without the original private keys), generate an Edge keypair first and register its public keys with the Cloud backend:
```bash
cd edge
mkdir -p keys
KEYS_DIR=./keys python3 -c "import crypto_utils"
cp keys/ecdsa_public.pem keys/mldsa_public.key ../cloud/edge_public_keys/
```
*(Skip this step if `cloud/edge_public_keys/` already matches your existing `edge/keys/`.)*

### 2. Cloud Backend (`cloud/`)
1. Ensure Firebase Storage and Realtime Database are enabled in your GCP project, and verify the Cloud Run service account has access to both (for local runs of `cloud/app.py`, place your key at `cloud/serviceAccountKey.json` and set `FIREBASE_CRED_PATH`; `cloud/.dockerignore` excludes `serviceAccountKey.json` from Cloud Run builds).
2. Ensure the trusted Edge public keys are present under `cloud/edge_public_keys/`.
3. Deploy to Google Cloud Run with the required Firebase environment variables:
   ```bash
   cd cloud
   gcloud run deploy edgesign-cloud \
     --source . \
     --region europe-west1 \
     --allow-unauthenticated \
     --set-env-vars FIREBASE_DB_URL="https://<PROJECT_ID>-default-rtdb.<REGION>.firebasedatabase.app",FIREBASE_STORAGE_BUCKET="<PROJECT_ID>.firebasestorage.app"
   ```
4. Copy the deployed service URL (referred to below as `<CLOUD_RUN_URL>`).

### 3. Edge Node (`edge/`)

**Option A — Docker (recommended):**
```bash
cd edge
docker build -t edgesign-edge:v2 .
docker run --rm \
  -p 0.0.0.0:5001:5000 \
  -v "$(pwd)/keys:/app/keys" \
  -e CLOUD_URL="<CLOUD_RUN_URL>" \
  edgesign-edge:v2
```

**Option B — Local Python virtual environment:**
```bash
cd edge
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
KEYS_DIR=./keys PORT=5001 CLOUD_URL="<CLOUD_RUN_URL>" python app.py
```

Verify the Edge node is reachable:
```bash
curl http://127.0.0.1:5001/health
```

### 4. Android Client (`android/`)
1. Open `edgeSign/android` in **Android Studio** and allow Gradle to sync.
2. Check [`MainActivity.kt`](android/app/src/main/java/com/edgesign/app/MainActivity.kt): `CLOUD_URL` points to your Cloud Run `/process-direct` endpoint, while `DEFAULT_EDGE_URL` defaults to `http://127.0.0.1:5001/process`.
3. Connect the app to your Edge node according to your environment (you can change the Edge URL directly in-app via the **`Edge IP`** button without recompiling):
   * **Android Emulator via ADB tunnel** *(recommended if a VPN or firewall blocks `10.0.2.2`)*:
     ```bash
     adb reverse tcp:5001 tcp:5001
     ```
     and keep `http://127.0.0.1:5001/process`.
   * **Android Emulator (direct host alias):** set `Edge IP` to `http://10.0.2.2:5001/process`.
   * **Physical device on the same LAN:** set `Edge IP` to `http://<HOST_LAN_IP>:5001/process`.
4. Run the app on an emulator or physical device, select an image from **Gallery** or **Camera (Full-Res)**, choose the pipeline (**Edge 3-Tier** vs **Cloud 2-Tier**) and algorithm (**ML-DSA-44** vs **ECDSA P-256**), and tap **Redact, Sign & Upload**.

---

## Adversarial Security & Anti-Replay Verification

`/verify-and-store` enforces two anti-replay defenses in addition to SHA-256 + EUF-CMA signature verification:
1. **Freshness Window (`±300s`, `MAX_MANIFEST_AGE_SEC`):** validates `capture_id` (UUID) and `timestamp_utc` (timezone-aware ISO-8601) before running signature verification (`403` on missing, malformed, or stale manifests).
2. **Atomic Replay Lock:** after signature verification and prior to Firebase Storage upload, atomically claims `used_capture_ids/{capture_id}` via a Firebase Realtime Database `transaction()` (`409` on duplicate/replay, safe across stateless Cloud Run instances).

Run the end-to-end adversarial suite (requires the local Edge node on `http://127.0.0.1:5001`, deployed Cloud Run, and `pip install requests`) for both `ML-DSA-44` and `ECDSA`:
```bash
python3 tests/test_security.py
```
Covers 1-bit image flip, metadata tampering (`device_metadata.pitch`), recomputed hash with original signature, 1-bit signature flip, stale timestamp (`> 5 min` → `403`), and valid upload (`200`) followed by immediate exact replay (`409`).

---

## Phase 4 — Automated Benchmark Results (15 Warm Runs / Config)

Benchmarks were executed across **3 image size tiers** (`480×320` / `51.1 KB`, `2048×1365` / `514.7 KB`, `4941×3294` / `3.55 MB`, derived from the same 8-face portrait), **2 architectures** (`3-Tier` Edge+Cloud vs. `2-Tier` direct-to-Cloud), and **2 signature schemes** (`ML-DSA-44` vs. `ECDSA P-256`). Cold/warm-up probes were isolated from **15 interleaved warm iterations** per configuration (`180` warm runs total).

Reproduce the full benchmark (requires the local Edge node running, deployed Cloud Run, and `pip install requests matplotlib numpy`) or regenerate charts from `benchmark/results/raw_runs.csv`:
```bash
python3 benchmark/run_benchmark.py --runs 15
python3 benchmark/run_benchmark.py --replot-only
```

### Summary (Warm Mean ± Std, p95)

Both tiers execute the identical **YuNet** redaction pipeline (`MAX_IMAGE_DIM=1280`, `JPEG_QUALITY=80`, detecting `8/8` faces across every configuration), ensuring a controlled architectural comparison.

| Tier | Architecture | Algorithm | Upstream Payload | Bandwidth Saved | Client E2E Latency (ms) | E2E p95 (ms) | CV Redaction (ms) | Sign / Verify (ms) |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Small (~50 KB)** | 3-Tier | ML-DSA-44 | `48.4 KB` | `3.03%` | `1,060.8 ± 417.2` | `1,684.6` | `40.9` | `26.7` / `16.7` |
| **Small (~50 KB)** | 3-Tier | ECDSA | `48.4 KB` | `3.03%` | `950.2 ± 320.7` | `1,580.3` | `18.8` | `0.44` / `0.26` |
| **Small (~50 KB)** | 2-Tier | ML-DSA-44 | `49.9 KB` | `0.00%` | `555.7 ± 268.9` | `1,048.6` | `20.6` | `85.3` / `—` |
| **Small (~50 KB)** | 2-Tier | ECDSA | `49.9 KB` | `0.00%` | `467.2 ± 412.8` | `1,074.6` | `22.9` | `0.22` / `—` |
| **Medium (~500 KB)** | 3-Tier | ML-DSA-44 | `207.1 KB` | **`58.80%`** | `1,409.9 ± 331.8` | `2,051.4` | `158.7` | `33.1` / `17.4` |
| **Medium (~500 KB)** | 3-Tier | ECDSA | `207.1 KB` | **`58.80%`** | `1,383.4 ± 495.4` | `2,176.1` | `117.3` | `0.22` / `0.29` |
| **Medium (~500 KB)** | 2-Tier | ML-DSA-44 | `502.6 KB` | `0.00%` | `1,094.4 ± 248.1` | `1,483.3` | `335.8` | `97.5` / `—` |
| **Medium (~500 KB)** | 2-Tier | ECDSA | `502.6 KB` | `0.00%` | `885.7 ± 181.7` | `1,181.2` | `263.0` | `0.24` / `—` |
| **High-Res (~3.4 MB)** | 3-Tier | ML-DSA-44 | `210.6 KB` | **`93.93%`** | `1,611.0 ± 308.4` | `2,113.9` | `240.8` | `28.6` / `16.5` |
| **High-Res (~3.4 MB)** | 3-Tier | ECDSA | `210.6 KB` | **`93.93%`** | `1,433.4 ± 302.3` | `1,932.2` | `215.8` | `0.31` / `0.34` |
| **High-Res (~3.4 MB)** | 2-Tier | ML-DSA-44 | `3,469.7 KB` | `0.00%` | `3,127.3 ± 509.7` | `3,778.1` | `551.4` | `94.6` / `—` |
| **High-Res (~3.4 MB)** | 2-Tier | ECDSA | `3,469.7 KB` | `0.00%` | `2,831.8 ± 680.8` | `3,887.8` | `560.0` | `0.23` / `—` |

### Key Findings & Methodological Notes
* **Bandwidth Savings:** Edge downscaling (`MAX_IMAGE_DIM=1280`) and redaction cut upstream payload by **58.80%** on medium images (`502.6 KB → 207.1 KB`) and **93.93%** on high-res smartphone photos (`3,469.7 KB → 210.6 KB`).
* **Latency Crossover:** On **Small (~50 KB)** and **Medium (~500 KB)** payloads, 2-Tier is faster end-to-end (`467–556 ms` and `886–1,094 ms` vs. `950–1,061 ms` and `1,383–1,410 ms`) because it avoids the extra Edge hop, at the cost of sending unredacted images to the Cloud and `2.4×` more upstream data on Medium. On **High-Res (~3.4 MB)** smartphone photos, 3-Tier becomes **~1.9×–2.0× faster** (`1,433–1,611 ms` vs. `2,832–3,127 ms`) because uploading raw megabytes (`2.17–2.37 s` network) plus serverless Cloud Run decode/CV (`~551–560 ms`) exceeds local Edge redaction (`~216–241 ms`) plus transferring only `210.6 KB`.
* **Post-Quantum Overhead (`ML-DSA-44`):** Signature size increases from `~71 B` (ECDSA DER) to `2,420 B` (~1.1% of a `~210 KB` image). `dilithium-py` is a pure-Python implementation, yielding `~27–33 ms` Edge signing (`~85–98 ms` on Cloud Run CPU) and `~17 ms` verification, compared to `<1 ms` expected in native C/`liboqs` implementations.

![Latency Breakdown](benchmark/results/charts/latency_breakdown.png)
![Bandwidth Savings](benchmark/results/charts/bandwidth_savings.png)
![PQC Overhead](benchmark/results/charts/pqc_overhead.png)

---

## Roadmap

- [x] **Phase 0 — Design & Cloud Setup:** Threat model (EUF-CMA), GCP project, Firebase Storage & Realtime Database.
- [x] **Phase 1 — Edge Node:** Dockerized OpenCV YuNet redaction pipeline with ML-DSA-44 and ECDSA P-256 signing.
- [x] **Phase 2 — Cloud Backend:** Cloud Run verification service (`/verify-and-store`, `/process-direct`) with Firebase persistence and anti-replay hardening (`±300s` freshness + RTDB transaction lock).
- [x] **Phase 3 — Android Client:** Kotlin/Compose app with live orientation sensors (`pitch`/`yaw`), architecture & algorithm toggles, redacted preview, and metrics readout.
- [x] **Phase 4 — Automated Benchmarking & Evaluation:** Warmed multi-run dataset collection (`benchmark/results/`), latency/bandwidth/PQC charts, and adversarial security test suite (`tests/test_security.py`).

---

## Security & Secrets Hygiene

Never commit credentials or private signing keys to version control. Ensure `.gitignore` excludes:
* `cloud/serviceAccountKey.json`
* `edge/keys/`
* `android/local.properties`, `android/.gradle/`, and `android/app/build/`
