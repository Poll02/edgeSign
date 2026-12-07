import os
import time
from pathlib import Path

import firebase_admin
from firebase_admin import credentials, db, storage

_initialized = False


def init_firebase():
    global _initialized
    if _initialized:
        return

    db_url = os.environ["FIREBASE_DB_URL"]
    bucket_name = os.environ["FIREBASE_STORAGE_BUCKET"]
    cred_path = os.environ.get("FIREBASE_CRED_PATH", "")

    options = {
        "databaseURL": db_url,
        "storageBucket": bucket_name,
    }

    if cred_path and Path(cred_path).exists():
        cred = credentials.Certificate(cred_path)
        firebase_admin.initialize_app(cred, options)
    else:
        # Su Cloud Run usa automaticamente il Service Account del progetto GCP
        firebase_admin.initialize_app(options=options)

    _initialized = True


def store_capture(uid: str, capture_id: str, image_bytes: bytes, record: dict):
    init_firebase()
    t0 = time.perf_counter()

    # 1. Upload JPEG su Firebase Storage
    storage_path = f"captures/{uid}/{capture_id}.jpg"
    bucket = storage.bucket()
    blob = bucket.blob(storage_path)
    blob.upload_from_string(image_bytes, content_type="image/jpeg")

    # 2. Salvataggio metadati + manifest + firma su Realtime Database
    record_to_save = {**record, "storage_path": storage_path}
    db.reference(f"captures/{uid}/{capture_id}").set(record_to_save)

    firebase_ms = round((time.perf_counter() - t0) * 1000, 3)
    return storage_path, firebase_ms