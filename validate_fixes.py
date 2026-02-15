"""Validation script for bug fixes - tests mic diagnostics and Gemini robustness."""

import os
import sys
import time
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent))

# Force UTF-8 encoding for Windows console
if sys.platform == "win32":
    import codecs

    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.buffer, errors="replace")
    sys.stderr = codecs.getwriter("utf-8")(sys.stderr.buffer, errors="replace")

print("=" * 70)
print("BUG FIX VALIDATION SCRIPT")
print("=" * 70)
print()


def test_gemini_provider():
    """Test Gemini provider robustness and error messages."""
    print("[TEST 1] Gemini Provider Initialization")
    print("-" * 70)

    # Save original env vars
    original_key = os.environ.get("GEMINI_API_KEY")

    try:
        # Test 1a: No API key
        print("\n[1a] Testing without API key...")
        if "GEMINI_API_KEY" in os.environ:
            del os.environ["GEMINI_API_KEY"]

        from backend.llm_provider import GeminiProvider

        provider = GeminiProvider()

        if not provider.available:
            print(f"  ✓ Provider correctly unavailable: {provider.error_message}")
        else:
            print("  ✗ Provider should be unavailable without API key")

        # Test 1b: With API key
        print("\n[1b] Testing with API key...")
        if original_key:
            os.environ["GEMINI_API_KEY"] = original_key
            provider = GeminiProvider()

            if provider.available:
                print(f"  ✓ Provider available and initialized successfully")
            else:
                print(f"  ✗ Provider unavailable: {provider.error_message}")
                print("     This is OK if google-genai SDK is not installed")
        else:
            print("  ⊘ Skipped (no API key in environment)")

        # Test 1c: SDK availability
        print("\n[1c] Testing google-genai SDK...")
        if provider.available:
            print(f"  ✓ Using google-genai SDK (required)")
        else:
            print("  ⊘ Skipped (provider unavailable)")
            print("     Install with: pip install google-genai")

    finally:
        # Restore env var
        if original_key:
            os.environ["GEMINI_API_KEY"] = original_key
        elif "GEMINI_API_KEY" in os.environ:
            del os.environ["GEMINI_API_KEY"]

    print("\n[TEST 1] Complete")
    print()


def test_audio_engine_status():
    """Test audio engine status endpoint for new diagnostic fields."""
    print("[TEST 2] Audio Engine Status Fields")
    print("-" * 70)

    from backend.audio_engine import AudioEngine

    engine = AudioEngine()

    print("\n[2a] Testing get_status() fields...")
    status = engine.get_status()

    # Check for new fields
    expected_mic_fields = [
        "tcp_connected",
        "bytes_received",
        "bytes_per_sec",
        "reconnect_count",
        "last_rx_age_ms",
        "drops",
        "silent",
        "warning",
    ]

    missing_fields = []
    for field in expected_mic_fields:
        if field not in status.get("mic", {}):
            missing_fields.append(field)

    if not missing_fields:
        print(f"  ✓ All expected mic fields present: {expected_mic_fields}")
    else:
        print(f"  ✗ Missing mic fields: {missing_fields}")

    # Check loopback fields
    expected_loopback_fields = expected_mic_fields.copy()

    missing_loopback_fields = []
    for field in expected_loopback_fields:
        if field not in status.get("loopback", {}):
            missing_loopback_fields.append(field)

    if not missing_loopback_fields:
        print(f"  ✓ All expected loopback fields present")
    else:
        print(f"  ✗ Missing loopback fields: {missing_loopback_fields}")

    print("\n[2b] Current status:")
    print(f"  Engine running: {status['engine']['running']}")
    print(f"  Mic connected: {status['mic']['tcp_connected']}")
    print(f"  Mic bytes/sec: {status['mic']['bytes_per_sec']}")
    print(f"  Mic silent: {status['mic']['silent']}")
    if status["mic"]["warning"]:
        print(f"  Mic warning: {status['mic']['warning']}")

    print("\n[TEST 2] Complete")
    print()


def test_audio_diagnostics():
    """Test audio diagnostics RMS computation."""
    print("[TEST 3] Audio Diagnostics RMS/Peak Computation")
    print("-" * 70)

    from backend.audio_diagnostics import AudioDiagnostics

    diag = AudioDiagnostics()

    # Test with known signal
    import struct

    print("\n[3a] Testing RMS computation with known signal...")

    # Generate 440Hz sine wave at full scale for 20ms (960 samples)
    import math

    sample_rate = 48000
    frequency = 440
    duration = 0.02  # 20ms
    num_samples = int(sample_rate * duration)

    samples = []
    for i in range(num_samples):
        t = i / sample_rate
        value = 32767 * math.sin(2 * math.pi * frequency * t)
        samples.append(int(value))

    # Pack as int16 little-endian
    audio_data = struct.pack(f"<{num_samples}h", *samples)

    rms = diag.compute_rms_int16(audio_data)
    min_sample, max_sample = diag.get_peak_int16(audio_data)

    # Expected RMS for full-scale sine wave: 32767 / sqrt(2) ≈ 23170
    expected_rms = 32767.0 / math.sqrt(2)
    rms_error = abs(rms - expected_rms) / expected_rms

    print(f"  Computed RMS: {rms:.1f}")
    print(f"  Expected RMS: {expected_rms:.1f}")
    print(f"  Error: {rms_error * 100:.2f}%")

    if rms_error < 0.05:
        print("  ✓ RMS computation accurate (< 5% error)")
    else:
        print(f"  ✗ RMS error too high: {rms_error * 100:.1f}%")

    print(f"\n[3b] Peak values: min={min_sample}, max={max_sample}")
    if min_sample < -30000 and max_sample > 30000:
        print("  ✓ Peak detection working (near full scale)")
    else:
        print("  ✗ Peak values unexpected for full-scale sine wave")

    # Test silence detection
    print("\n[3c] Testing silence detection...")
    silence = struct.pack(f"<{num_samples}h", *[0] * num_samples)
    silence_rms = diag.compute_rms_int16(silence)
    is_silent = diag.is_silence(silence_rms)

    print(f"  Silence RMS: {silence_rms:.1f}")
    print(f"  Is silent: {is_silent}")

    if silence_rms < 1.0 and is_silent:
        print("  ✓ Silence detection working")
    else:
        print("  ✗ Silence detection failed")

    print("\n[TEST 3] Complete")
    print()


def test_env_loading():
    """Test .env file loading from correct location."""
    print("[TEST 4] Environment Variable Loading")
    print("-" * 70)

    project_root = Path(__file__).parent
    env_path = project_root / ".env"

    print(f"\n[4a] Checking for .env file...")
    print(f"  Project root: {project_root}")
    print(f"  .env path: {env_path}")
    print(f"  .env exists: {env_path.exists()}")

    if env_path.exists():
        print("  ✓ .env file found")

        # Check if it has GEMINI_API_KEY
        with open(env_path, "r") as f:
            content = f.read()

        if "GEMINI_API_KEY" in content:
            print("  ✓ GEMINI_API_KEY defined in .env")
        else:
            print("  ⚠ GEMINI_API_KEY not found in .env (set it if using Gemini)")
    else:
        print("  ⚠ .env file not found (create one if needed)")

    print("\n[4b] Checking current environment...")
    gemini_key = os.environ.get("GEMINI_API_KEY")
    if gemini_key:
        masked = gemini_key[:4] + "***" + gemini_key[-4:] if len(gemini_key) > 8 else "***"
        print(f"  ✓ GEMINI_API_KEY loaded: {masked}")
    else:
        print("  ⚠ GEMINI_API_KEY not in environment")

    print("\n[TEST 4] Complete")
    print()


def test_engine_exists():
    """Test that audio engine executable exists."""
    print("[TEST 5] Audio Engine Executable")
    print("-" * 70)

    engine_path = Path("engine/build/Release/audio_engine.exe")

    print(f"\n[5a] Checking for engine executable...")
    print(f"  Path: {engine_path}")
    print(f"  Exists: {engine_path.exists()}")

    if engine_path.exists():
        print("  ✓ Audio engine executable found")

        # Check file size (should be > 100KB for a valid exe)
        size = engine_path.stat().st_size
        size_kb = size / 1024

        print(f"  Size: {size_kb:.1f} KB")

        if size_kb > 100:
            print("  ✓ Executable size looks reasonable")
        else:
            print("  ✗ Executable size too small (may be corrupted)")
    else:
        print("  ✗ Audio engine not found")
        print("     Run: cd engine && build.bat")

    print("\n[TEST 5] Complete")
    print()


def main():
    """Run all validation tests."""
    print("Starting validation tests...\n")

    try:
        test_gemini_provider()
        test_audio_engine_status()
        test_audio_diagnostics()
        test_env_loading()
        test_engine_exists()

        print("=" * 70)
        print("VALIDATION COMPLETE")
        print("=" * 70)
        print()
        print("Next steps:")
        print("1. If tests failed, check the error messages above")
        print("2. Set GEMINI_API_KEY in .env file")
        print("3. Optionally set MIC_DEVICE_NAME to select specific microphone")
        print("4. Run: python -m backend.main")
        print("5. Check startup logs for device list and RMS levels")
        print("6. Check /audio/status endpoint for health signals")
        print()

    except Exception as e:
        print(f"\n✗ VALIDATION FAILED WITH EXCEPTION:")
        print(f"  {type(e).__name__}: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
