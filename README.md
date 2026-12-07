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

## Preliminary Validation Results (Warm 3-Tier Run)

End-to-end validation using a sample portrait (`22,861 B`) with **ML-DSA-44** on a warm Cloud Run instance:

| Metric | Measured Value |
| :--- | :--- |
| Original Payload Size | `22,861 B` |
| Redacted Payload Size | `16,221 B` |
| **Upstream Bandwidth Saved** | **29.05%** |
| ML-DSA-44 Signature Size | `2,420 B` |
| Edge CV Redaction (`cv_ms`) | `99.53 ms` |
| Edge PQC Signing (`sign_ms`) | `49.19 ms` |
| Total Edge Processing (`total_edge_ms`) | `152.21 ms` |
| Cloud Signature Verification (`verify_ms`) | `13.42 ms` |
| Firebase Storage + RTDB Write (`firebase_ms`) | `195.24 ms` |
| Total Cloud Processing (`total_cloud_ms`) | `211.15 ms` |
| **Total 3-Tier Pipeline Latency** | **`1,504.85 ms`** |

*(Full multi-run statistical benchmarks comparing 3-Tier vs 2-Tier and ML-DSA-44 vs ECDSA across multiple image resolutions will be added in Phase 4.)*

---

## Roadmap

- [x] **Phase 0 — Design & Cloud Setup:** Threat model (EUF-CMA), GCP project, Firebase Storage & Realtime Database.
- [x] **Phase 1 — Edge Node:** Dockerized OpenCV redaction pipeline with ML-DSA-44 and ECDSA P-256 signing.
- [x] **Phase 2 — Cloud Backend:** Cloud Run verification service (`/verify-and-store`, `/process-direct`) with Firebase persistence.
- [x] **Phase 3 — Android Client:** Kotlin/Compose app with live orientation sensors (`pitch`/`yaw`), architecture & algorithm toggles, redacted preview, and metrics readout.
- [ ] **Phase 4 — Automated Benchmarking & Evaluation:** Warmed multi-run dataset collection, latency/bandwidth breakdown plots, and PQC overhead analysis.

---

## Security & Secrets Hygiene

Never commit credentials or private signing keys to version control. Ensure `.gitignore` excludes:
* `cloud/serviceAccountKey.json`
* `edge/keys/`
* `android/local.properties`, `android/.gradle/`, and `android/app/build/`
