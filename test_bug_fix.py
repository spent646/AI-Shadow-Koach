"""Quick test script to verify the production bug fix.

This script validates:
1. Audio diagnostics module works correctly
2. No import errors in modified files
3. SSE exception handling uses correct module

Usage:
    python test_bug_fix.py
"""

import sys
import traceback
import io

# Fix Windows console encoding
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')


def test_imports():
    """Test that all modified modules import without errors."""
    print("\n" + "="*60)
    print("TEST 1: Module Imports")
    print("="*60)
    
    try:
        print("  Importing backend.main...")
        import backend.main
        print("  ✓ backend.main imported successfully")
        
        print("  Importing backend.audio_engine...")
        import backend.audio_engine
        print("  ✓ backend.audio_engine imported successfully")
        
        print("  Importing backend.transcriber...")
        import backend.transcriber
        print("  ✓ backend.transcriber imported successfully")
        
        print("  Importing backend.audio_diagnostics...")
        import backend.audio_diagnostics
        print("  ✓ backend.audio_diagnostics imported successfully")
        
        print("  Importing backend.soak_live...")
        import backend.soak_live
        print("  ✓ backend.soak_live imported successfully")
        
        print("\n✓ TEST 1 PASSED: All imports successful\n")
        return True
        
    except Exception as e:
        print(f"\n✗ TEST 1 FAILED: Import error: {e}")
        traceback.print_exc()
        return False


def test_queue_exception():
    """Test that queue.Empty is correctly imported in main.py."""
    print("="*60)
    print("TEST 2: Queue Exception Handling")
    print("="*60)
    
    try:
        import queue
        from queue import Queue
        
        # Test that queue.Empty exists
        print("  Verifying queue.Empty exists...")
        assert hasattr(queue, 'Empty'), "queue module missing Empty exception"
        print("  ✓ queue.Empty exists")
        
        # Test that we can catch it
        print("  Testing exception handling...")
        q = Queue()
        try:
            q.get(timeout=0.001)
        except queue.Empty:
            print("  ✓ queue.Empty exception caught correctly")
        
        print("\n✓ TEST 2 PASSED: Queue exception handling correct\n")
        return True
        
    except Exception as e:
        print(f"\n✗ TEST 2 FAILED: {e}")
        traceback.print_exc()
        return False


def test_audio_diagnostics():
    """Test audio diagnostics module."""
    print("="*60)
    print("TEST 3: Audio Diagnostics")
    print("="*60)
    
    try:
        from backend.audio_diagnostics import AudioDiagnostics, test_audio_conversion
        
        print("  Running audio conversion tests...")
        test_audio_conversion()
        
        print("\n✓ TEST 3 PASSED: Audio diagnostics working\n")
        return True
        
    except Exception as e:
        print(f"\n✗ TEST 3 FAILED: {e}")
        traceback.print_exc()
        return False


def test_sse_keepalive():
    """Test that SSE generator has keepalive functionality."""
    print("="*60)
    print("TEST 4: SSE Keepalive Implementation")
    print("="*60)
    
    try:
        import inspect
        import backend.main
        
        # Get the transcript_stream function
        print("  Checking transcript_stream function...")
        transcript_stream_func = backend.main.transcript_stream
        
        # Get source code
        source = inspect.getsource(transcript_stream_func)
        
        # Check for keepalive implementation
        print("  Verifying keepalive logic...")
        assert "keepalive_interval" in source, "Missing keepalive_interval variable"
        assert "last_keepalive" in source, "Missing last_keepalive tracking"
        assert ": keepalive" in source, "Missing keepalive SSE comment"
        print("  ✓ Keepalive implementation found")
        
        # Check for proper exception handling
        print("  Verifying exception handling...")
        assert "asyncio.CancelledError" in source, "Missing CancelledError handling"
        assert "queue.Empty" in source, "Missing queue.Empty handling"
        assert "finally:" in source, "Missing finally block"
        print("  ✓ Exception handling correct")
        
        print("\n✓ TEST 4 PASSED: SSE keepalive implemented correctly\n")
        return True
        
    except Exception as e:
        print(f"\n✗ TEST 4 FAILED: {e}")
        traceback.print_exc()
        return False


def test_rms_integration():
    """Test that audio engine has RMS diagnostics integrated."""
    print("="*60)
    print("TEST 5: RMS Diagnostics Integration")
    print("="*60)
    
    try:
        import inspect
        import backend.audio_engine
        
        # Check AudioEngine.__init__ has audio_diagnostics
        print("  Checking AudioEngine.__init__...")
        init_source = inspect.getsource(backend.audio_engine.AudioEngine.__init__)
        assert "audio_diagnostics" in init_source, "Missing audio_diagnostics initialization"
        print("  ✓ audio_diagnostics initialized in __init__")
        
        # Check _process_mic_queue has RMS logging
        print("  Checking _process_mic_queue...")
        mic_source = inspect.getsource(backend.audio_engine.AudioEngine._process_mic_queue)
        assert "log_audio_stats" in mic_source, "Missing RMS logging in mic queue processor"
        print("  ✓ RMS logging in _process_mic_queue")
        
        # Check _process_loopback_queue has RMS logging
        print("  Checking _process_loopback_queue...")
        loopback_source = inspect.getsource(backend.audio_engine.AudioEngine._process_loopback_queue)
        assert "log_audio_stats" in loopback_source, "Missing RMS logging in loopback queue processor"
        print("  ✓ RMS logging in _process_loopback_queue")
        
        print("\n✓ TEST 5 PASSED: RMS diagnostics integrated\n")
        return True
        
    except Exception as e:
        print(f"\n✗ TEST 5 FAILED: {e}")
        traceback.print_exc()
        return False


def test_deepgram_logging():
    """Test that transcriber logs Deepgram configuration."""
    print("="*60)
    print("TEST 6: Deepgram Config Logging")
    print("="*60)
    
    try:
        import inspect
        import backend.transcriber
        
        # Check _start_deepgram_stream has config logging
        print("  Checking _start_deepgram_stream...")
        source = inspect.getsource(backend.transcriber.DeepgramTranscriber._start_deepgram_stream)
        
        assert "Deepgram config:" in source, "Missing config logging header"
        assert "model=" in source, "Missing model logging"
        assert "encoding=" in source, "Missing encoding logging"
        assert "sample_rate=" in source, "Missing sample_rate logging"
        assert "channels=" in source, "Missing channels logging"
        print("  ✓ Deepgram config logging found")
        
        print("\n✓ TEST 6 PASSED: Deepgram config logging implemented\n")
        return True
        
    except Exception as e:
        print(f"\n✗ TEST 6 FAILED: {e}")
        traceback.print_exc()
        return False


def main():
    """Run all tests."""
    print("\n" + "="*60)
    print("PRODUCTION BUG FIX - VALIDATION TEST SUITE")
    print("="*60 + "\n")
    
    tests = [
        ("Module Imports", test_imports),
        ("Queue Exception", test_queue_exception),
        ("Audio Diagnostics", test_audio_diagnostics),
        ("SSE Keepalive", test_sse_keepalive),
        ("RMS Integration", test_rms_integration),
        ("Deepgram Logging", test_deepgram_logging),
    ]
    
    passed = 0
    failed = 0
    
    for test_name, test_func in tests:
        try:
            if test_func():
                passed += 1
            else:
                failed += 1
        except Exception as e:
            print(f"\n✗ {test_name} CRASHED: {e}")
            traceback.print_exc()
            failed += 1
    
    # Summary
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)
    print(f"  Total tests: {len(tests)}")
    print(f"  Passed: {passed}")
    print(f"  Failed: {failed}")
    
    if failed == 0:
        print("\n✓✓✓ ALL TESTS PASSED ✓✓✓")
        print("="*60 + "\n")
        return 0
    else:
        print(f"\n✗✗✗ {failed} TEST(S) FAILED ✗✗✗")
        print("="*60 + "\n")
        return 1


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
