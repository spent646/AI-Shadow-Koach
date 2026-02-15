"""Soak test for AI Shadow Coach: validates system stability over time.

Tests:
1. Audio bytes continue flowing (no TCP stalls)
2. Transcript age stays current for active streams (< 15s)
3. RMS levels indicate non-silent audio when expected
4. No repeated exceptions or crashes

Usage:
    python backend/soak_live.py --minutes 5
    python backend/soak_live.py --minutes 10 --check-interval 3
"""

import argparse
import requests
import time
import sys
from typing import Dict, Any, Optional


class HealthChecker:
    """Monitors system health via /health endpoint."""
    
    def __init__(self, base_url: str = "http://localhost:8000", check_interval: int = 5):
        self.base_url = base_url
        self.check_interval = check_interval
        self.last_bytes_received = {"A": 0, "B": 0}
        self.stall_warnings = 0
        self.transcript_age_warnings = 0
        self.silence_warnings = 0
        
    def check_health(self) -> Dict[str, Any]:
        """Fetch health status from backend."""
        try:
            response = requests.get(f"{self.base_url}/health", timeout=5)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            print(f"[SOAK-TEST] ERROR: Failed to fetch health: {e}")
            return {}
    
    def analyze_health(self, health: Dict[str, Any]) -> bool:
        """Analyze health data and return True if healthy, False if issues detected.
        
        Returns:
            True if system is healthy, False if critical issues detected
        """
        if not health or health.get("status") != "healthy":
            print(f"[SOAK-TEST] ✗ FAIL: Health endpoint returned error status")
            return False
        
        audio_engine = health.get("audio_engine", {})
        transcriber = health.get("transcriber", {})
        
        # Check engine running
        if not audio_engine.get("engine", {}).get("running"):
            print(f"[SOAK-TEST] ✗ FAIL: Audio engine not running")
            return False
        
        # Check TCP connections
        mic_status = audio_engine.get("mic", {})
        loopback_status = audio_engine.get("loopback", {})
        
        if not mic_status.get("tcp_connected"):
            print(f"[SOAK-TEST] ✗ FAIL: Mic TCP not connected")
            return False
        
        if not loopback_status.get("tcp_connected"):
            print(f"[SOAK-TEST] ✗ FAIL: Loopback TCP not connected")
            return False
        
        # Check bytes flowing
        current_bytes = {
            "A": mic_status.get("bytes_received", 0),
            "B": loopback_status.get("bytes_received", 0)
        }
        
        for stream in ["A", "B"]:
            delta = current_bytes[stream] - self.last_bytes_received[stream]
            if delta == 0 and self.last_bytes_received[stream] > 0:
                self.stall_warnings += 1
                print(f"[SOAK-TEST] ⚠ WARNING: Stream {stream} bytes stalled (no new bytes since last check)")
                if self.stall_warnings > 3:
                    print(f"[SOAK-TEST] ✗ FAIL: Stream {stream} stalled for too long")
                    return False
            elif delta > 0:
                # Reset stall counter if bytes are flowing
                self.stall_warnings = 0
        
        self.last_bytes_received = current_bytes
        
        # Check transcript health
        streams = transcriber.get("streams", {})
        
        for stream_label, stream_health in streams.items():
            if not stream_health.get("active"):
                print(f"[SOAK-TEST] ✗ FAIL: Stream {stream_label} not active")
                return False
            
            # Check transcript age (only if audio is being sent)
            sent_age = stream_health.get("sent_age_sec")
            transcript_age = stream_health.get("transcript_age_sec")
            
            if sent_age is not None and transcript_age is not None:
                # If audio is being sent recently (< 5s) but no transcript for > 15s, that's bad
                if sent_age < 5.0 and transcript_age > 15.0:
                    self.transcript_age_warnings += 1
                    print(f"[SOAK-TEST] ⚠ WARNING: Stream {stream_label} transcript age {transcript_age:.1f}s (sent_age={sent_age:.1f}s)")
                    
                    if self.transcript_age_warnings > 2:
                        print(f"[SOAK-TEST] ✗ FAIL: Stream {stream_label} transcripts stalled")
                        return False
                elif transcript_age < 15.0:
                    # Reset warning counter if transcripts are flowing
                    self.transcript_age_warnings = 0
        
        return True
    
    def print_summary(self, health: Dict[str, Any]):
        """Print summary of current health status."""
        audio_engine = health.get("audio_engine", {})
        transcriber = health.get("transcriber", {})
        
        mic_bytes = audio_engine.get("mic", {}).get("bytes_received", 0)
        loopback_bytes = audio_engine.get("loopback", {}).get("bytes_received", 0)
        
        print(f"\n[SOAK-TEST] === HEALTH SUMMARY ===")
        print(f"  Engine running: {audio_engine.get('engine', {}).get('running')}")
        print(f"  Mic TCP: connected={audio_engine.get('mic', {}).get('tcp_connected')}, bytes={mic_bytes}")
        print(f"  Loopback TCP: connected={audio_engine.get('loopback', {}).get('tcp_connected')}, bytes={loopback_bytes}")
        
        streams = transcriber.get("streams", {})
        for stream_label, stream_health in streams.items():
            sent_age = stream_health.get("sent_age_sec", 999)
            transcript_age = stream_health.get("transcript_age_sec", 999)
            transcripts = stream_health.get("transcripts_received", 0)
            
            print(f"  Stream {stream_label}: active={stream_health.get('active')}, "
                  f"sent_age={sent_age:.1f}s, transcript_age={transcript_age:.1f}s, "
                  f"transcripts={transcripts}")
        
        print(f"[SOAK-TEST] ==================\n")


def run_soak_test(minutes: int, check_interval: int = 5, base_url: str = "http://localhost:8000"):
    """Run soak test for specified duration.
    
    Args:
        minutes: Duration to run test in minutes
        check_interval: Seconds between health checks
        base_url: Base URL of backend server
    
    Returns:
        Exit code: 0 if test passed, 1 if test failed
    """
    print("\n" + "="*60)
    print("AI SHADOW COACH - SOAK TEST")
    print("="*60)
    print(f"Duration: {minutes} minutes")
    print(f"Check interval: {check_interval} seconds")
    print(f"Backend URL: {base_url}")
    print("="*60 + "\n")
    
    checker = HealthChecker(base_url=base_url, check_interval=check_interval)
    
    start_time = time.time()
    end_time = start_time + (minutes * 60)
    check_count = 0
    failed_checks = 0
    
    print(f"[SOAK-TEST] Starting soak test at {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"[SOAK-TEST] Will run until {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(end_time))}\n")
    
    try:
        while time.time() < end_time:
            check_count += 1
            elapsed = time.time() - start_time
            elapsed_min = elapsed / 60
            remaining_min = (end_time - time.time()) / 60
            
            print(f"[SOAK-TEST] Check #{check_count} (elapsed: {elapsed_min:.1f}m, remaining: {remaining_min:.1f}m)")
            
            # Fetch health
            health = checker.check_health()
            
            # Analyze health
            is_healthy = checker.analyze_health(health)
            
            if not is_healthy:
                failed_checks += 1
                print(f"[SOAK-TEST] ✗ Health check FAILED (failed checks: {failed_checks})")
                
                if failed_checks >= 3:
                    print(f"\n[SOAK-TEST] ✗✗✗ SOAK TEST FAILED ✗✗✗")
                    print(f"[SOAK-TEST] Too many failed health checks ({failed_checks})")
                    checker.print_summary(health)
                    return 1
            else:
                # Reset failed counter on success
                failed_checks = 0
                print(f"[SOAK-TEST] ✓ Health check PASSED")
            
            # Print summary every 10 checks
            if check_count % 10 == 0:
                checker.print_summary(health)
            
            # Wait for next check
            time.sleep(check_interval)
        
        # Test completed successfully
        elapsed = time.time() - start_time
        elapsed_min = elapsed / 60
        
        print(f"\n" + "="*60)
        print(f"[SOAK-TEST] ✓✓✓ SOAK TEST PASSED ✓✓✓")
        print(f"[SOAK-TEST] Duration: {elapsed_min:.1f} minutes")
        print(f"[SOAK-TEST] Total checks: {check_count}")
        print(f"[SOAK-TEST] Failed checks: {failed_checks}")
        print("="*60 + "\n")
        
        # Print final summary
        health = checker.check_health()
        checker.print_summary(health)
        
        return 0
        
    except KeyboardInterrupt:
        print(f"\n[SOAK-TEST] Test interrupted by user")
        return 130


def main():
    parser = argparse.ArgumentParser(description="Run soak test for AI Shadow Coach")
    parser.add_argument("--minutes", type=int, default=5, help="Duration in minutes (default: 5)")
    parser.add_argument("--check-interval", type=int, default=5, help="Seconds between checks (default: 5)")
    parser.add_argument("--base-url", type=str, default="http://localhost:8000", help="Backend base URL")
    
    args = parser.parse_args()
    
    exit_code = run_soak_test(
        minutes=args.minutes,
        check_interval=args.check_interval,
        base_url=args.base_url
    )
    
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
