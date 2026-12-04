// PRESENZA Native Fingerprint SDK Bridge (C++ Skeleton)
// Compile as a shared library (.dll on Windows, .so on Linux) and load via Python ctypes/pybind11
// inside RealFingerprintAdapter (presenza/backend/app/hardware/fingerprint.py).

#include <cstdint>
#include <cstring>

extern "C" {

    // Returns 1 on success, 0 on failure
    int fp_connect(const char* port) {
        if (!port) return 0;
        // TODO: Call vendor SDK init/open (e.g., ZKTeco ZKFPM_OpenDevice or DigitalPersona)
        return 1;
    }

    // Captures a fingerprint template into out_buf (up to max_len bytes).
    // Returns actual template byte length, or -1 on error.
    int fp_capture(uint8_t* out_buf, int max_len) {
        if (!out_buf || max_len <= 0) return -1;
        // TODO: Call vendor SDK capture & template extraction
        return 0;
    }

    // Matches two templates. Returns similarity score [0.0, 1.0].
    double fp_verify(const uint8_t* tpl_a, int len_a, const uint8_t* tpl_b, int len_b) {
        if (!tpl_a || !tpl_b || len_a <= 0 || len_b <= 0) return 0.0;
        // TODO: Call vendor SDK 1:1 template match
        return 0.0;
    }

    void fp_disconnect() {
        // TODO: Call vendor SDK close/terminate
    }
}
