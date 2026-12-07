import time
import cv2
import numpy as np

# Uses Haar cascade classifier for face detection, which is fast and works well for frontal faces.
FACE_CASCADE = cv2.CascadeClassifier(
    cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
)


def redact_image(image_bytes: bytes, max_width: int = 1280, jpeg_quality: int = 85):
    t0 = time.perf_counter()

    # Decodes JPEG image bytes into a NumPy array
    np_arr = np.frombuffer(image_bytes, np.uint8)
    img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Impossibile decodificare l'immagine ricevuta.")

    # Resizing for performance if the image is too large
    h, w = img.shape[:2]
    if w > max_width:
        scale = max_width / float(w)
        img = cv2.resize(img, (max_width, int(h * scale)), interpolation=cv2.INTER_AREA)

    # Face detection on grayscale copy
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    faces = FACE_CASCADE.detectMultiScale(
        gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30)
    )

    bboxes = []
    for (x, y, fw, fh) in faces:
        roi = img[y : y + fh, x : x + fw]
        # Strong gaussian blur to effectively redact the face
        k = max(31, (min(fw, fh) // 3) | 1)
        img[y : y + fh, x : x + fw] = cv2.GaussianBlur(roi, (k, k), 30)
        bboxes.append({"x": int(x), "y": int(y), "w": int(fw), "h": int(fh)})

    # JPEG recompression with specified quality
    ok, encoded = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), jpeg_quality])
    if not ok:
        raise RuntimeError("Errore durante la ricompressione JPEG.")

    cv_time_ms = round((time.perf_counter() - t0) * 1000, 3)
    return encoded.tobytes(), bboxes, cv_time_ms