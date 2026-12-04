# Fingerprint Hardware SDK Integration Guide

PRESENZA uses a **Hardware Abstraction Layer** (`FingerprintDevice` in `presenza/backend/app/hardware/fingerprint.py`) so physical fingerprint scanners can be swapped without modifying the attendance or API logic.

## Architecture

```
Physical Scanner (USB / Serial / LAN)
        │
        ▼
Vendor SDK / C++ Bridge (presenza/hardware/fingerprint/cpp/fingerprint_sdk_bridge.cpp)
        │
        ▼
RealFingerprintAdapter (implements FingerprintDevice)
        │
        ▼
FastAPI (/api/v1/fingerprint/*) ──▶ PostgreSQL (biometric_templates & attendance)
        │
        ▼
Next.js Frontend (/attendance/fingerprint)
```

> **Note:** Web browsers cannot access USB/Serial fingerprint scanners directly. The scanner must always communicate with the local Python/C++ service.

## Switching from `MockFingerprintAdapter` (DEMO MODE) to `RealFingerprintAdapter`

1. Install your scanner's Windows/Linux driver and C++ SDK (e.g., ZKTeco ZKFinger, DigitalPersona U.are.U, or Suprema BioMini).
2. Implement `fp_connect`, `fp_capture`, `fp_verify`, and `fp_disconnect` in `fingerprint_sdk_bridge.cpp` and compile to a `.dll` (Windows) or `.so` (Linux).
3. Load the compiled library via `ctypes` inside `RealFingerprintAdapter` in `presenza/backend/app/hardware/fingerprint.py`.
4. Replace `_device = MockFingerprintAdapter()` with `_device = RealFingerprintAdapter(port="USB0")` in `presenza/backend/app/api/fingerprint.py`.
