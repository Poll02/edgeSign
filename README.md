# EdgeSign

![Kotlin](https://img.shields.io/badge/Android-Kotlin%20%2B%20Compose-7F52FF?logo=kotlin&logoColor=white)
![Python](https://img.shields.io/badge/Backend-Python%203.12%20%2F%20Flask-3776AB?logo=python&logoColor=white)
![Docker](https://img.shields.io/badge/Edge-Docker-2496ED?logo=docker&logoColor=white)
![Google Cloud Run](https://img.shields.io/badge/Cloud-Google%20Cloud%20Run-4285F4?logo=googlecloud&logoColor=white)
![Firebase](https://img.shields.io/badge/Storage-Firebase-FFCA28?logo=firebase&logoColor=black)
![PQC](https://img.shields.io/badge/Crypto-ML--DSA--44%20(FIPS%20204)%20%7C%20ECDSA%20P--256-0A7E07)

**EdgeSign** is a 3-tier, privacy-preserving media capture and cryptographic provenance system. Sensitive visual content (faces) is redacted locally on a trusted **Edge node** before leaving the local network, then authenticated with **post-quantum digital signatures (ML-DSA-44)** or classical **ECDSA (P-256)** and verified on a serverless **Cloud Run** backend before storage in **Firebase**.

The repository also includes a **2-tier direct-to-cloud baseline** to benchmark end-to-end latency, bandwidth savings, and post-quantum cryptographic overhead against the 3-tier architecture.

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
│   ├── Dockerfile
│   ├── requirements.txt
│   └── keys/                 # Local private/public keys (git-ignored)
└── cloud/                    # Tier 3: Serverless Cloud Run backend + Firebase integration
    ├── app.py
    ├── Dockerfile
    ├── requirements.txt
    ├── edge_public_keys/     # Registered trusted Edge public keys
    └── serviceAccountKey.json # Firebase Admin credentials (git-ignored)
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

### 1. Cloud Backend (`cloud/`)
1. Place your Firebase Admin service account JSON at `cloud/serviceAccountKey.json` *(excluded from Git)*.
2. Ensure the trusted Edge public keys are present under `cloud/edge_public_keys/`.
3. Deploy to Google Cloud Run:
   ```bash
   cd cloud
   gcloud run deploy edgesign-cloud \
     --source . \
     --region europe-west1 \
     --allow-unauthenticated
   ```
4. Copy the deployed service URL (referred to below as `<CLOUD_RUN_URL>`).

### 2. Edge Node (`edge/`)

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
PORT=5001 CLOUD_URL="<CLOUD_RUN_URL>" python app.py
```

Verify the Edge node is reachable:
```bash
curl [http://127.0.0.1:5001/health](http://127.0.0.1:5001/health)
```

### 3. Android Client (`android/`)
1. Open `edgesign/android` in **Android Studio** and allow Gradle to sync.
2. In `app/src/main/java/com/edgesign/app/MainActivity.kt`, set `EDGE_URL` and `CLOUD_URL` to match your environment:
   * **Android Emulator (default):** `http://10.0.2.2:5001/process`
   * **Android Emulator via ADB tunnel** *(recommended if a VPN or firewall blocks `10.0.2.2`)*:
     ```bash
     adb reverse tcp:5001 tcp:5001
     ```
     and set `EDGE_URL = "http://127.0.0.1:5001/process"`.
   * **Physical device on the same LAN:** `http://<HOST_LAN_IP>:5001/process`.
3. Run the app on an emulator or physical device, select an image from **Gallery** or **Camera**, choose the pipeline (**Edge 3-Tier** vs **Cloud 2-Tier**) and algorithm (**ML-DSA-44** vs **ECDSA**), and tap **Sign & Upload**.

---

## Adversarial Security & Anti-Replay Verification

`/verify-and-store` enforces two anti-replay defenses in addition to SHA-256 + EUF-CMA signature verification:
1. **Freshness Window (`±300s`, `MAX_MANIFEST_AGE_SEC`):** validates `capture_id` (UUID) and `timestamp_utc` (timezone-aware ISO-8601) before running signature verification (`403` on missing, malformed, or stale manifests).
2. **Atomic Replay Lock:** after signature verification and prior to Firebase Storage upload, atomically claims `used_capture_ids/{capture_id}` via a Firebase Realtime Database `transaction()` (`409` on duplicate/replay, safe across stateless Cloud Run instances).

Run the end-to-end adversarial suite (against local Edge + deployed Cloud Run) for both `ML-DSA-44` and `ECDSA`:
```bash
python3 tests/test_security.py
```
Covers 1-bit image flip, metadata tampering (`device_metadata.pitch`), recomputed hash with original signature, 1-bit signature flip, stale timestamp (`> 5 min` → `403`), and valid upload (`200`) followed by immediate exact replay (`409`).

---

## Phase 4 — Automated Benchmark Results (15 Warm Runs / Config)

Benchmarks were executed across **3 image size tiers** (`480×320` / `51.1 KB`, `2048×1365` / `514.7 KB`, `4941×3294` / `3.55 MB`, derived from the same 8-face portrait), **2 architectures** (`3-Tier` Edge+Cloud vs. `2-Tier` direct-to-Cloud), and **2 signature schemes** (`ML-DSA-44` vs. `ECDSA P-256`). Cold/warm-up probes were isolated from **15 interleaved warm iterations** per configuration (`180` warm runs total).

Reproduce the full benchmark or regenerate charts from `benchmark/results/raw_runs.csv`:
```bash
python3 benchmark/run_benchmark.py --runs 15
python3 benchmark/run_benchmark.py --replot-only
```

### Summary (Warm Mean ± Std, p95)

| Tier | Architecture | Algorithm | Upstream Payload | Bandwidth Saved | Client E2E Latency (ms) | E2E p95 (ms) | CV Redaction (ms) | Sign / Verify (ms) |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Small (~50 KB)** | 3-Tier | ML-DSA-44 | `48.4 KB` | `3.03%` | `1,374.8 ± 385.6` | `1,890.2` | `24.8` | `27.6` / `16.1` |
| **Small (~50 KB)** | 3-Tier | ECDSA | `48.4 KB` | `3.03%` | `1,218.6 ± 339.3` | `1,767.9` | `24.5` | `0.64` / `0.23` |
| **Small (~50 KB)** | 2-Tier | ML-DSA-44 | `49.9 KB` | `0.00%` | `873.0 ± 370.8` | `1,513.6` | `187.0` | `108.3` / `—` |
| **Small (~50 KB)** | 2-Tier | ECDSA | `49.9 KB` | `0.00%` | `706.5 ± 241.0` | `1,079.4` | `181.2` | `0.30` / `—` |
| **Medium (~500 KB)** | 3-Tier | ML-DSA-44 | `207.1 KB` | **`58.80%`** | `1,557.7 ± 286.2` | `1,986.3` | `136.3` | `32.1` / `16.2` |
| **Medium (~500 KB)** | 3-Tier | ECDSA | `207.1 KB` | **`58.80%`** | `1,603.9 ± 582.9` | `2,486.7` | `117.4` | `0.18` / `0.24` |
| **Medium (~500 KB)** | 2-Tier | ML-DSA-44 | `502.6 KB` | `0.00%` | `2,752.2 ± 266.8` | `3,257.7` | `1,898.6` | `101.5` / `—` |
| **Medium (~500 KB)** | 2-Tier | ECDSA | `502.6 KB` | `0.00%` | `2,543.9 ± 107.0` | `2,706.9` | `1,892.2` | `0.23` / `—` |
| **High-Res (~3.4 MB)** | 3-Tier | ML-DSA-44 | `210.6 KB` | **`93.93%`** | `2,001.1 ± 741.8` | `3,186.1` | `243.0` | `26.2` / `16.5` |
| **High-Res (~3.4 MB)** | 3-Tier | ECDSA | `210.6 KB` | **`93.93%`** | `1,794.1 ± 588.6` | `2,967.2` | `213.1` | `0.40` / `0.22` |
| **High-Res (~3.4 MB)** | 2-Tier | ML-DSA-44 | `3,469.7 KB` | `0.00%` | `5,193.5 ± 1656.5` | `7,580.1` | `2,292.6` | `175.9` / `—` |
| **High-Res (~3.4 MB)** | 2-Tier | ECDSA | `3,469.7 KB` | `0.00%` | `4,631.9 ± 447.2` | `5,314.8` | `2,247.1` | `0.30` / `—` |

### Key Findings & Methodological Notes
* **Bandwidth Savings:** Edge downscaling (`MAX_IMAGE_DIM=1280`) and redaction cut upstream payload by **58.80%** on medium images and **93.93%** on high-res smartphone photos (`3,469.7 KB → 210.6 KB`).
* **Latency Crossover:** On tiny `~50 KB` payloads, 2-Tier avoids the extra Edge hop (`706–873 ms` vs. `1,219–1,375 ms`), though 3-Tier still preserves local privacy. Starting at **Medium (~500 KB)** and **High-Res (~3.4 MB)**, 3-Tier becomes **~1.6×–1.8×** and **~2.6× faster** end-to-end because local YuNet redaction (`~117–243 ms`) and reduced upload size outweigh the extra hop compared to serverless Cloud Run CPU redaction + full-payload transfer (`~2.5–5.2 s`).
* **Detection Consistency:** Edge YuNet detected all `8/8` faces across all three tiers, whereas the 2-Tier Cloud Haar Cascade detector varied (`1` on Small, `11` on Medium, `10` on High-Res).
* **Post-Quantum Overhead (`ML-DSA-44`):** Signature size increases from `~71 B` (ECDSA DER) to `2,420 B` (negligible relative to `~210 KB` images). `dilithium-py` is a pure-Python implementation, yielding `~26–32 ms` Edge signing (`~102–176 ms` on Cloud Run CPU) and `~16 ms` verification, compared to `<1 ms` expected in native C/`liboqs` implementations.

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
