"""Soak test for AI Shadow Coach - simulates real-time load."""

import time
import threading
import random
from queue import Queue
from backend.signals_analyzer import SignalsAnalyzer
from backend.transcriber import DeepgramTranscriber
from backend.models import TranscriptEvent


class SoakTest:
    """Soak test that simulates sustained transcript ingestion."""
    
    def __init__(self, duration_seconds=120, transcript_rate_hz=2.0):
        """Initialize soak test.
        
        Args:
            duration_seconds: How long to run the test
            transcript_rate_hz: Transcripts per second to simulate
        """
        self.duration_seconds = duration_seconds
        self.transcript_rate_hz = transcript_rate_hz
        self.errors = []
        self.warnings = []
        self.stop_event = threading.Event()
        
        # Metrics
        self.transcripts_generated = 0
        self.transcripts_ingested = 0
        self.analysis_count = 0
        self.max_queue_size = 0
        self.transcript_ages = []
        
    def run(self):
        """Run the soak test."""
        print(f"\n{'='*60}")
        print(f"SOAK TEST: {self.duration_seconds}s @ {self.transcript_rate_hz} transcripts/sec")
        print(f"{'='*60}\n")
        
        # Create mock LLM provider
        class MockLLM:
            def __init__(self, test):
                self.test = test
            
            def analyze_transcript(self, lines):
                self.test.analysis_count += 1
                time.sleep(random.uniform(0.1, 0.5))  # Simulate LLM latency
                return {
                    "reasoning": {"severity": "low", "bullets": [], "evidence": [], "socratic_question": ""},
                    "accountability": {"severity": "low", "bullets": [], "evidence": [], "socratic_question": ""},
                    "language": {"severity": "low", "bullets": [], "evidence": [], "socratic_question": ""},
                    "drift": {"severity": "low", "bullets": [], "evidence": [], "socratic_question": ""},
                    "best_next_question": "Test?",
                    "confidence": 0.8
                }
        
        # Create signals analyzer
        mock_llm = MockLLM(self)
        analyzer = SignalsAnalyzer(
            llm_provider=mock_llm,
            cooldown_seconds=5.0,
            min_new_lines=2
        )
        
        # Start transcript generator thread
        generator_thread = threading.Thread(target=self._generate_transcripts, args=(analyzer,))
        generator_thread.daemon = True
        generator_thread.start()
        
        # Start monitoring thread
        monitor_thread = threading.Thread(target=self._monitor, args=(analyzer,))
        monitor_thread.daemon = True
        monitor_thread.start()
        
        # Run for specified duration
        start_time = time.time()
        try:
            while time.time() - start_time < self.duration_seconds:
                time.sleep(1.0)
                elapsed = time.time() - start_time
                progress = (elapsed / self.duration_seconds) * 100
                print(f"Progress: {progress:.1f}% ({int(elapsed)}s / {self.duration_seconds}s)", end="\r")
        
        except KeyboardInterrupt:
            print("\nSoak test interrupted by user")
        
        finally:
            # Stop threads
            self.stop_event.set()
            generator_thread.join(timeout=2.0)
            monitor_thread.join(timeout=2.0)
            
            # Shutdown analyzer
            analyzer.shutdown()
        
        # Print results
        self._print_results()
        
        # Determine pass/fail
        return self._evaluate_results()
    
    def _generate_transcripts(self, analyzer):
        """Generate mock transcript events."""
        streams = ["A", "B"]
        texts = [
            "The quick brown fox jumps over the lazy dog",
            "Machine learning models require large datasets",
            "Climate change is affecting global weather patterns",
            "Software engineering involves design and testing",
            "Quantum computing uses qubits instead of bits"
        ]
        
        interval = 1.0 / self.transcript_rate_hz
        
        while not self.stop_event.is_set():
            try:
                # Generate transcript event
                event = TranscriptEvent(
                    ts=time.time(),
                    stream=random.choice(streams),
                    text=random.choice(texts),
                    is_final=True
                )
                
                self.transcripts_generated += 1
                
                # Ingest into analyzer
                should_analyze = analyzer.add_final_transcript(event)
                self.transcripts_ingested += 1
                
                if should_analyze:
                    analyzer.analyze_async()
                
                # Sleep until next event
                time.sleep(interval)
                
            except Exception as e:
                self.errors.append(f"Generator error: {e}")
    
    def _monitor(self, analyzer):
        """Monitor analyzer health."""
        last_analysis_count = 0
        stall_start_time = None
        
        while not self.stop_event.is_set():
            try:
                time.sleep(5.0)  # Check every 5 seconds
                
                # Get current metrics
                with analyzer.analysis_lock:
                    buffer_size = len(analyzer.transcript_buffer)
                    analysis_in_progress = analyzer.analysis_in_progress
                    current_analysis_count = self.analysis_count
                
                self.max_queue_size = max(self.max_queue_size, buffer_size)
                
                # Check for stalls
                if current_analysis_count == last_analysis_count and buffer_size > 10:
                    if stall_start_time is None:
                        stall_start_time = time.time()
                    elif time.time() - stall_start_time > 30.0:
                        self.errors.append(f"Analysis stalled for >30s (buffer_size={buffer_size})")
                else:
                    stall_start_time = None
                    last_analysis_count = current_analysis_count
                
                # Check transcript age
                if buffer_size > 0:
                    with analyzer.analysis_lock:
                        last_transcript = list(analyzer.transcript_buffer)[-1]
                    transcript_age = time.time() - last_transcript.ts
                    self.transcript_ages.append(transcript_age)
                    
                    # Warn if transcript age exceeds threshold
                    if transcript_age > 60.0:
                        self.warnings.append(f"Transcript age high: {transcript_age:.1f}s")
                
                # Check for drops (buffer overflow)
                if buffer_size >= 1000:
                    self.warnings.append(f"Buffer at capacity: {buffer_size} events")
                
            except Exception as e:
                self.errors.append(f"Monitor error: {e}")
    
    def _print_results(self):
        """Print test results."""
        print(f"\n\n{'='*60}")
        print("SOAK TEST RESULTS")
        print(f"{'='*60}\n")
        
        print(f"Duration: {self.duration_seconds}s")
        print(f"Transcript Rate: {self.transcript_rate_hz} Hz")
        print(f"Transcripts Generated: {self.transcripts_generated}")
        print(f"Transcripts Ingested: {self.transcripts_ingested}")
        print(f"Analysis Count: {self.analysis_count}")
        print(f"Max Buffer Size: {self.max_queue_size}")
        
        if self.transcript_ages:
            avg_age = sum(self.transcript_ages) / len(self.transcript_ages)
            max_age = max(self.transcript_ages)
            print(f"Avg Transcript Age: {avg_age:.2f}s")
            print(f"Max Transcript Age: {max_age:.2f}s")
        
        if self.errors:
            print(f"\nERRORS ({len(self.errors)}):")
            for error in self.errors:
                print(f"  - {error}")
        
        if self.warnings:
            print(f"\nWARNINGS ({len(self.warnings)}):")
            for warning in self.warnings:
                print(f"  - {warning}")
        
        print(f"\n{'='*60}\n")
    
    def _evaluate_results(self):
        """Evaluate test results and return pass/fail."""
        # Failure conditions
        if self.errors:
            print(f"❌ FAILED: {len(self.errors)} error(s) occurred")
            return False
        
        # Check for transcript ingestion issues
        expected_transcripts = int(self.duration_seconds * self.transcript_rate_hz * 0.9)  # 90% tolerance
        if self.transcripts_ingested < expected_transcripts:
            print(f"❌ FAILED: Only ingested {self.transcripts_ingested}/{expected_transcripts} expected transcripts")
            return False
        
        # Check for excessive transcript age
        if self.transcript_ages:
            max_age = max(self.transcript_ages)
            if max_age > 120.0:  # 2 minutes
                print(f"❌ FAILED: Max transcript age {max_age:.1f}s exceeds threshold (120s)")
                return False
        
        # Check for buffer overflow
        if self.max_queue_size >= 1000:
            print(f"⚠️  WARNING: Buffer reached capacity ({self.max_queue_size} events)")
        
        print("✅ PASSED: All checks passed")
        return True


def main():
    """Run soak test."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Soak test for AI Shadow Coach")
    parser.add_argument("--duration", type=int, default=120, help="Test duration in seconds")
    parser.add_argument("--rate", type=float, default=2.0, help="Transcript rate in Hz")
    args = parser.parse_args()
    
    test = SoakTest(duration_seconds=args.duration, transcript_rate_hz=args.rate)
    passed = test.run()
    
    exit(0 if passed else 1)


if __name__ == "__main__":
    main()
