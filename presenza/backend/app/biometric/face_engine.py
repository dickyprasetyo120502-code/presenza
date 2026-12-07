import base64
import hashlib
import json
from dataclasses import dataclass

import cv2
import numpy as np
from cryptography.fernet import Fernet

from app.core.config import get_settings

settings = get_settings()

# Derive a deterministic 32-byte Fernet key from SECRET_KEY
_key_bytes = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
_fernet = Fernet(base64.urlsafe_b64encode(_key_bytes))

_CascadeCls = getattr(cv2, "CascadeClassifier", None) or getattr(
    getattr(cv2, "objdetect", None), "CascadeClassifier", None
)
_haarcascades = getattr(getattr(cv2, "data", None), "haarcascades", "")
_face_cascade = (
    _CascadeCls(_haarcascades + "haarcascade_frontalface_default.xml")
    if _CascadeCls and _haarcascades
    else None
)
_eye_cascade = (
    _CascadeCls(_haarcascades + "haarcascade_eye.xml")
    if _CascadeCls and _haarcascades
    else None
)


@dataclass
class FaceAnalysisResult:
    detected: bool
    liveness_passed: bool
    liveness_reason: str
    embedding: np.ndarray | None = None


def decode_base64_image(data_url: str) -> np.ndarray:
    """Decodes a base64 data URL (or raw base64) into an OpenCV BGR image."""
    encoded = data_url.split(",", 1)[1] if "," in data_url else data_url
    raw = base64.b64decode(encoded)
    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Invalid image data.")
    return img


def extract_embedding_and_check_liveness(image: np.ndarray) -> FaceAnalysisResult:
    """
    1. Detects the primary face using OpenCV Haar Cascade.
    2. Checks image sharpness (Laplacian variance) and eye presence for liveness.
    3. Extracts a normalized 256-D facial feature embedding (L2-normalized).
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    if _face_cascade is not None:
        faces = _face_cascade.detectMultiScale(
            gray, scaleFactor=1.15, minNeighbors=5, minSize=(80, 80)
        )
        if len(faces) == 0:
            return FaceAnalysisResult(
                detected=False,
                liveness_passed=False,
                liveness_reason="Wajah tidak terdeteksi. Posisikan wajah tepat di tengah kotak pemindaian.",
            )
        x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
    else:
        # Center-ROI fallback when Haar cascade is unavailable
        ih, iw = gray.shape[:2]
        w, h = int(iw * 0.45), int(ih * 0.6)
        x, y = (iw - w) // 2, (ih - h) // 2

    face_gray = gray[y : y + h, x : x + w]

    # Brightness check
    mean_brightness = float(np.mean(face_gray))
    if mean_brightness < 60.0:
        return FaceAnalysisResult(
            detected=True,
            liveness_passed=False,
            liveness_reason="Pencahayaan terlalu gelap. Mohon nyalakan lampu atau menghadap ke sumber cahaya.",
        )
    if mean_brightness > 220.0:
        return FaceAnalysisResult(
            detected=True,
            liveness_passed=False,
            liveness_reason="Pencahayaan terlalu silau. Kurangi cahaya berlebih di sekitar wajah.",
        )

    # Liveness check 1: Sharpness / anti-spoof blur check
    laplacian_var = float(cv2.Laplacian(face_gray, cv2.CV_64F).var())
    if laplacian_var < 25.0:
        return FaceAnalysisResult(
            detected=True,
            liveness_passed=False,
            liveness_reason="Gambar terlalu buram (blur). Diam sejenak dan pastikan lensa kamera bersih.",
        )

    # Liveness check 2: Eye detection inside upper face region (when available)
    if _eye_cascade is not None:
        upper_face = face_gray[0 : int(h * 0.6), :]
        eyes = _eye_cascade.detectMultiScale(upper_face, scaleFactor=1.1, minNeighbors=3)
        if len(eyes) == 0:
            return FaceAnalysisResult(
                detected=True,
                liveness_passed=False,
                liveness_reason="Mata tidak terlihat jelas. Tatap langsung ke kamera dan pastikan tidak tertutup.",
            )

    # Extract normalized 256-D embedding from aligned 16x16 equalized face patch
    resized = cv2.resize(face_gray, (16, 16), interpolation=cv2.INTER_AREA)
    equalized = cv2.equalizeHist(resized)
    vec = equalized.flatten().astype(np.float32)
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec = vec / norm

    return FaceAnalysisResult(
        detected=True,
        liveness_passed=True,
        liveness_reason="OK",
        embedding=vec,
    )


def encrypt_embedding(embedding: np.ndarray) -> bytes:
    payload = json.dumps(embedding.tolist()).encode("utf-8")
    return _fernet.encrypt(payload)


def decrypt_embedding(encrypted: bytes) -> np.ndarray:
    raw = _fernet.decrypt(encrypted)
    return np.array(json.loads(raw.decode("utf-8")), dtype=np.float32)


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)
