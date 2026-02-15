"""Test script to validate dependency fixes and health checks."""

import sys
import time
import requests


def test_imports():
    """Test that all dependencies import correctly."""
    print("=" * 60)
    print("TEST: Import Dependencies")
    print("=" * 60)
    
    try:
        import importlib.metadata
        import fastapi
        import starlette
        import google.genai
        
        print("[PASS] All imports successful")
        print(f"  fastapi:      {fastapi.__version__}")
        print(f"  starlette:    {starlette.__version__}")
        anyio_version = importlib.metadata.version("anyio")
        print(f"  anyio:        {anyio_version}")
        print(f"  google-genai: {google.genai.__version__}")
        print()
        
        # Check version requirements
        assert fastapi.__version__ >= "0.110.0", f"FastAPI version {fastapi.__version__} < 0.110.0"
        assert starlette.__version__ >= "0.36.0", f"Starlette version {starlette.__version__} < 0.36.0"
        assert anyio_version >= "4.0.0", f"anyio version {anyio_version} < 4.0.0"
        
        print("[PASS] Version requirements met")
        print()
        return True
    except Exception as e:
        print(f"[FAIL] Import test failed: {e}")
        return False


def test_server_health():
    """Test server health endpoint."""
    print("=" * 60)
    print("TEST: Server Health Check")
    print("=" * 60)
    
    try:
        response = requests.get("http://localhost:8000/health", timeout=5)
        print(f"Status Code: {response.status_code}")
        
        if response.status_code == 200:
            data = response.json()
            print(f"[PASS] /health endpoint working")
            print(f"  Status: {data.get('status')}")
            print()
            return True
        else:
            print(f"[FAIL] Health check returned {response.status_code}")
            return False
    except Exception as e:
        print(f"[FAIL] Health check failed: {e}")
        return False


def test_signals_endpoint():
    """Test signals endpoint."""
    print("=" * 60)
    print("TEST: Signals Endpoint")
    print("=" * 60)
    
    try:
        response = requests.get("http://localhost:8000/signals/current", timeout=5)
        print(f"Status Code: {response.status_code}")
        
        if response.status_code == 200:
            data = response.json()
            print(f"[PASS] /signals/current endpoint working")
            print(f"  Has reasoning: {'reasoning' in data}")
            print(f"  Has accountability: {'accountability' in data}")
            print(f"  Has language: {'language' in data}")
            print(f"  Has drift: {'drift' in data}")
            print()
            return True
        else:
            print(f"[FAIL] Signals endpoint returned {response.status_code}")
            return False
    except Exception as e:
        print(f"[FAIL] Signals endpoint failed: {e}")
        return False


def main():
    """Run all tests."""
    print("\n")
    print("=" * 60)
    print("DEPENDENCY FIX VALIDATION")
    print("=" * 60)
    print()
    
    results = {
        "imports": test_imports(),
        "health": test_server_health(),
        "signals": test_signals_endpoint(),
    }
    
    print("=" * 60)
    print("SUMMARY")
    print("=" * 60)
    for test_name, passed in results.items():
        status = "[PASS]" if passed else "[FAIL]"
        print(f"{test_name:20s} {status}")
    print()
    
    all_passed = all(results.values())
    if all_passed:
        print("[PASS] All tests passed!")
        return 0
    else:
        print("[FAIL] Some tests failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())
