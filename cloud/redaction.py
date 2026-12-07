import os
import threading
import time
from typing import Dict, List, Tuple

import cv2
import numpy as np

MODEL_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "models",
    "face_detection_yunet_2023mar.onnx",
)
MAX_IMAGE_DIM = int(os.environ.get("MAX_IMAGE_DIM", 1280))
JPEG_QUALITY = int(os.environ.get("JPEG_QUALITY", 80))
SCORE_THRESHOLD = float(os.environ.get("YUNET_SCORE_THRESHOLD", 0.55))

if not os.path.isfile(MODEL_PATH):
    raise FileNotFoundError(
        f"YuNet model not found at '{MODEL_PATH}'. "
        "Download face_detection_yunet_2023mar.onnx into cloud/models/ before starting."
    )

# Initialize OpenCV YuNet face detector once at module import
_detector_lock = threading.Lock()
_face_detector = cv2.FaceDetectorYN.create(
    model=MODEL_PATH,
    config="",
    input_size=(320, 320),
    score_threshold=SCORE_THRESHOLD,
    nms_threshold=0.3,
    top_k=5000,
)


def _resize_if_needed(img: np.ndarray, max_dim: int) -> np.ndarray:
    """Downscales large images while preserving aspect ratio for faster, more accurate detection."""
    h, w = img.shape[:2]
    longest = max(h, w)
    if longest <= max_dim:
        return img
    scale = max_dim / float(longest)
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    return cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)


def redact_image(image_bytes: bytes) -> Tuple[bytes, List[Dict[str, int]], float]:
    """
    Decodes raw image bytes, detects and blurs faces using OpenCV YuNet,
    and re-encodes the redacted image as JPEG.

    Returns:
        (redacted_jpeg_bytes, bounding_boxes, cv_elapsed_ms)
    """
    t0 = time.perf_counter()

    np_arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Unable to decode uploaded image bytes")

    img = _resize_if_needed(img, MAX_IMAGE_DIM)
    h, w = img.shape[:2]

    # setInputSize mutates detector state, so guard inference with a lock
    with _detector_lock:
        _face_detector.setInputSize((w, h))
        _, faces = _face_detector.detect(img)

    bboxes: List[Dict[str, int]] = []
    if faces is not None:
        for face in faces:
            x, y, bw, bh = map(int, face[:4])
            # Clamp coordinates to image boundaries
            x1 = max(0, x)
            y1 = max(0, y)
            x2 = min(w, x + bw)
            y2 = min(h, y + bh)

            if x2 > x1 and y2 > y1:
                roi = img[y1:y2, x1:x2]
                # Adaptive odd kernel size proportional to face dimensions
                k = max(31, (min(x2 - x1, y2 - y1) // 2) | 1)
                img[y1:y2, x1:x2] = cv2.GaussianBlur(roi, (k, k), 0)
                bboxes.append(
                    {
                        "x": x1,
                        "y": y1,
                        "w": x2 - x1,
                        "h": y2 - y1,
                    }
                )

    ok, encoded = cv2.imencode(
        ".jpg",
        img,
        [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY],
    )
    if not ok:
        raise ValueError("Failed to encode redacted image to JPEG")

    cv_ms = round((time.perf_counter() - t0) * 1000, 3)
    return encoded.tobytes(), bboxes, cv_ms
