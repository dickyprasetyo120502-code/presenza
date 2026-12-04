from abc import ABC, abstractmethod
from dataclasses import dataclass
import hashlib


@dataclass
class DeviceStatus:
    connected: bool
    device_id: str
    device_name: str
    demo_mode: bool
    message: str


@dataclass
class CaptureResult:
    success: bool
    template_bytes: bytes | None
    quality_score: int
    message: str


@dataclass
class VerifyResult:
    matched: bool
    score: float
    message: str


class FingerprintDevice(ABC):
    """Abstract hardware interface so physical scanners can be swapped without changing core logic."""

    @abstractmethod
    def connect(self) -> bool:
        pass

    @abstractmethod
    def capture(self, employee_code: str | None = None) -> CaptureResult:
        pass

    @abstractmethod
    def verify(self, captured_template: bytes, stored_template: bytes) -> VerifyResult:
        pass

    @abstractmethod
    def getDeviceStatus(self) -> DeviceStatus:
        pass

    @abstractmethod
    def disconnect(self) -> None:
        pass


class MockFingerprintAdapter(FingerprintDevice):
    """
    DEMO MODE adapter for development when no physical USB/Serial scanner is attached.
    This must NEVER be treated as real biometric verification in production.
    """

    def __init__(self, device_id: str = "MOCK-FP-01"):
        self.device_id = device_id
        self.connected = False

    def connect(self) -> bool:
        self.connected = True
        return True

    def capture(self, employee_code: str | None = None) -> CaptureResult:
        if not self.connected:
            self.connect()
        seed = (employee_code or "DEMO-FINGER").encode("utf-8")
        digest = hashlib.sha256(seed).digest()
        return CaptureResult(
            success=True,
            template_bytes=digest,
            quality_score=95,
            message="DEMO MODE: Simulated fingerprint template captured.",
        )

    def verify(self, captured_template: bytes, stored_template: bytes) -> VerifyResult:
        matched = captured_template == stored_template
        return VerifyResult(
            matched=matched,
            score=1.0 if matched else 0.0,
            message="DEMO MODE: Simulated match." if matched else "DEMO MODE: No match.",
        )

    def getDeviceStatus(self) -> DeviceStatus:
        return DeviceStatus(
            connected=self.connected,
            device_id=self.device_id,
            device_name="Virtual Fingerprint Scanner (DEMO MODE)",
            demo_mode=True,
            message="Running in DEMO MODE. Connect a physical SDK for real hardware.",
        )

    def disconnect(self) -> None:
        self.connected = False


class RealFingerprintAdapter(FingerprintDevice):
    """
    Production adapter stub for physical USB/Serial fingerprint scanners
    (e.g., ZKTeco, DigitalPersona, Suprema) via C++ native bridge or vendor SDK.
    """

    def __init__(self, port: str = "USB0"):
        self.port = port
        self.connected = False

    def connect(self) -> bool:
        raise NotImplementedError("Physical fingerprint SDK not yet attached.")

    def capture(self, employee_code: str | None = None) -> CaptureResult:
        raise NotImplementedError("Physical fingerprint SDK not yet attached.")

    def verify(self, captured_template: bytes, stored_template: bytes) -> VerifyResult:
        raise NotImplementedError("Physical fingerprint SDK not yet attached.")

    def getDeviceStatus(self) -> DeviceStatus:
        return DeviceStatus(
            connected=False,
            device_id="REAL-FP-01",
            device_name=f"Physical Scanner ({self.port})",
            demo_mode=False,
            message="Physical hardware driver not connected.",
        )

    def disconnect(self) -> None:
        self.connected = False
