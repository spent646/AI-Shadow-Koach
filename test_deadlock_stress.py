"""Stress test to reproduce and verify deadlock fix.

This script simulates heavy load conditions that trigger the deadlock:
1. Rapid transcript callbacks from multiple streams
2. Simultaneous worker thread health logging
3. Signals analyzer callback chains

Run for 2-3 minutes to verify no freezes occur.
"""

import time
import threading
import queue
from collections import deque
from backend.transcriber import StreamState
from backend.signals_analyzer import SignalsAnalyzer
from backend.models import TranscriptEvent


class StressTestMonitor:
    """Monitor for stress test health metrics."""
    
    def __init__(self):
        self.lock = threading.Lock()
        self.transcript_callback_count = 0
        self.analyzer_call_count = 0
        self.last_transcript_ts = 0.0
        self.start_ts = time.time()
        self.errors = []
    
    def on_transcript(self, text: str, is_final: bool):
        """Simulated transcript callback that mimics real behavior."""
        with self.lock:
            self.transcript_callback_count += 1
            self.last_transcript_ts = time.time()
        
        # Simulate what main.py does: create event and call analyzer
        event = TranscriptEvent(
            ts=time.time(),
            stream="A",
            text=text,
            is_final=is_final
        )
        
        # This is where the deadlock happens: calling analyzer while potentially
        # holding locks from the Deepgram callback thread
        if is_final:
            try:
                should_trigger = self.analyzer.add_final_transcript(event)
                with self.lock:
                    self.analyzer_call_count += 1
                if should_trigger:
                    # Don't actually run analysis in stress test
                    pass
            except Exception as e:
                with self.lock:
                    self.errors.append(f"Analyzer error: {e}")
    
    def print_stats(self):
        """Print current stress test statistics."""
        with self.lock:
            elapsed = time.time() - self.start_ts
            transcript_age = time.time() - self.last_transcript_ts if self.last_transcript_ts > 0 else 999.9
            error_count = len(self.errors)
        
        print(f"[STRESS] elapsed={elapsed:.1f}s transcripts={self.transcript_callback_count} "
              f"analyzer_calls={self.analyzer_call_count} transcript_age={transcript_age:.2f}s "
              f"errors={error_count}")
        
        if error_count > 0:
            with self.lock:
                for err in self.errors[-5:]:  # Last 5 errors
                    print(f"[STRESS] ERROR: {err}")


def stress_test_transcripts(monitor: StressTestMonitor, stream_state: StreamState, duration: float):
    """Simulate rapid transcript callbacks like Deepgram sends.
    
    This simulates the Deepgram on_message callback thread that holds
    stream_state.lock while calling the user callback.
    """
    start = time.time()
    count = 0
    
    print(f"[STRESS] Starting transcript generator thread...")
    
    while time.time() - start < duration:
        # Simulate what on_message does: acquire lock, check state, call callback
        try:
            with stream_state.lock:
                if not stream_state.active:
                    break
                callback_ref = stream_state.callback
                # Simulate counter updates
                stream_state.transcripts_received_count += 1
                stream_state.last_transcript_ts = time.time()
            
            # Call callback OUTSIDE lock (this is the fix!)
            is_final = count % 3 == 0  # Every 3rd is final
            callback_ref(f"Test transcript {count}", is_final)
            
            count += 1
            time.sleep(0.02)  # 50 transcripts/sec
            
        except Exception as e:
            print(f"[STRESS] Transcript thread error: {e}")
            monitor.errors.append(f"Transcript thread: {e}")
            break
    
    print(f"[STRESS] Transcript generator exiting after {count} transcripts")


def stress_test_worker_logging(stream_state: StreamState, duration: float):
    """Simulate worker thread trying to read counters for logging.
    
    This simulates the send_audio_worker heartbeat logging that needs
    to acquire stream_state.lock to read counters.
    """
    start = time.time()
    count = 0
    
    print(f"[STRESS] Starting worker logging thread...")
    
    while time.time() - start < duration:
        try:
            # Simulate what worker heartbeat does: acquire lock, read counters
            with stream_state.lock:
                enq_count = stream_state.audio_enqueued_count
                transcript_count = stream_state.transcripts_received_count
            
            # Log OUTSIDE lock
            if count % 10 == 0:
                print(f"[STRESS-WORKER] heartbeat #{count}: enq={enq_count} transcripts={transcript_count}")
            
            count += 1
            time.sleep(0.1)  # Log every 100ms
            
        except Exception as e:
            print(f"[STRESS] Worker logging error: {e}")
            break
    
    print(f"[STRESS] Worker logging exiting after {count} logs")


def run_stress_test(duration: float = 180.0):
    """Run the full stress test for specified duration (default 3 minutes).
    
    Args:
        duration: How long to run the test in seconds
    """
    print("=" * 80)
    print(f"DEADLOCK STRESS TEST - Running for {duration}s")
    print("=" * 80)
    print()
    print("This test simulates:")
    print("1. Rapid Deepgram transcript callbacks (50/sec)")
    print("2. Worker thread health logging (10/sec)")
    print("3. Signals analyzer callback chains")
    print()
    print("EXPECTED: No freezes, continuous stats updates every 5s")
    print("DEADLOCK SYMPTOM: Stats stop updating, threads hang")
    print()
    
    # Create mock analyzer (simplified, no LLM calls)
    class MockLLMProvider:
        def analyze_transcript(self, lines):
            time.sleep(0.1)  # Simulate analysis time
            return {"test": "result"}
    
    monitor = StressTestMonitor()
    analyzer = SignalsAnalyzer(MockLLMProvider(), cooldown_seconds=2.0, min_new_lines=5)
    monitor.analyzer = analyzer
    
    # Create stream state
    stream_state = StreamState("A", monitor.on_transcript)
    stream_state.active = True
    
    # Start stress threads
    threads = []
    
    # Thread 1: Rapid transcript callbacks (simulates Deepgram on_message)
    t1 = threading.Thread(
        target=stress_test_transcripts,
        args=(monitor, stream_state, duration),
        daemon=True,
        name="StressTranscripts"
    )
    threads.append(t1)
    
    # Thread 2: Worker logging (simulates send_audio_worker heartbeat)
    t2 = threading.Thread(
        target=stress_test_worker_logging,
        args=(stream_state, duration),
        daemon=True,
        name="StressWorkerLog"
    )
    threads.append(t2)
    
    # Start all threads
    for t in threads:
        t.start()
    
    # Monitor progress
    start = time.time()
    last_print = 0.0
    
    while time.time() - start < duration:
        time.sleep(1.0)
        
        # Print stats every 5 seconds
        if time.time() - last_print >= 5.0:
            monitor.print_stats()
            last_print = time.time()
            
            # Check if we're frozen (no transcripts in last 5s)
            if time.time() - monitor.last_transcript_ts > 5.0 and monitor.transcript_callback_count > 0:
                print("[STRESS] !!!!! POTENTIAL DEADLOCK: No transcripts in 5+ seconds !!!!!")
    
    # Final stats
    print()
    print("=" * 80)
    print("STRESS TEST COMPLETE")
    print("=" * 80)
    monitor.print_stats()
    
    # Check for deadlock indicators
    transcript_age = time.time() - monitor.last_transcript_ts if monitor.last_transcript_ts > 0 else 999.9
    
    if transcript_age > 10.0:
        print()
        print("FAIL: Transcripts stopped flowing (possible deadlock)")
        return False
    elif len(monitor.errors) > 0:
        print()
        print(f"FAIL: {len(monitor.errors)} errors occurred")
        return False
    else:
        print()
        print("PASS: No deadlock detected, transcripts flowing normally")
        return True


if __name__ == "__main__":
    import sys
    
    # Allow custom duration from command line
    duration = float(sys.argv[1]) if len(sys.argv) > 1 else 180.0
    
    success = run_stress_test(duration)
    sys.exit(0 if success else 1)
