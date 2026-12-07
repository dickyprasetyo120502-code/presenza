import numpy as np
from fastapi.testclient import TestClient

from app.biometric.face_engine import (
    cosine_similarity,
    decrypt_embedding,
    encrypt_embedding,
)
from app.core.security import create_access_token, decode_access_token, hash_password, verify_password
from app.hardware.fingerprint import MockFingerprintAdapter
from main import app

client = TestClient(app)


def test_health_check():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_password_hashing_and_jwt():
    hashed = hash_password("presenza123")
    assert hashed != "presenza123"
    assert verify_password("presenza123", hashed) is True
    assert verify_password("wrong", hashed) is False

    token = create_access_token({"sub": "1", "role": "ADMIN"})
    payload = decode_access_token(token)
    assert payload is not None
    assert payload["sub"] == "1"
    assert payload["role"] == "ADMIN"


def test_face_embedding_encryption_and_similarity():
    vec = np.ones(256, dtype=np.float32)
    vec = vec / np.linalg.norm(vec)

    encrypted = encrypt_embedding(vec)
    assert isinstance(encrypted, bytes)
    decrypted = decrypt_embedding(encrypted)
    assert np.allclose(vec, decrypted)
    assert cosine_similarity(vec, decrypted) > 0.999


def test_mock_fingerprint_adapter_demo_mode():
    adapter = MockFingerprintAdapter()
    assert adapter.connect() is True
    status = adapter.getDeviceStatus()
    assert status.demo_mode is True
    assert status.connected is True

    cap = adapter.capture("EMP-001")
    assert cap.success is True
    assert cap.template_bytes is not None

    ver = adapter.verify(cap.template_bytes, cap.template_bytes)
    assert ver.matched is True
    assert ver.score == 1.0


def test_protected_endpoints_require_auth():
    assert client.get("/api/v1/employees").status_code in (401, 403)
    assert client.get("/api/v1/dashboard").status_code in (401, 403)
    assert client.get("/api/v1/attendance").status_code in (401, 403)
