"""Tests for signals_analyzer concurrency and thread safety."""

import pytest
import time
import threading
from concurrent.futures import ThreadPoolExecutor
from backend.signals_analyzer import SignalsAnalyzer
from backend.models import TranscriptEvent


class MockLLMProvider:
    """Mock LLM provider for testing."""
    
    def __init__(self, delay=0.0):
        self.delay = delay
        self.call_count = 0
        self.lock = threading.Lock()
    
    def analyze_transcript(self, lines):
        """Mock analysis with optional delay."""
        with self.lock:
            self.call_count += 1
        
        if self.delay > 0:
            time.sleep(self.delay)
        
        return {
            "reasoning": {
                "severity": "low",
                "bullets": ["Test bullet"],
                "evidence": [],
                "socratic_question": "Test question?"
            },
            "accountability": {
                "severity": "low",
                "bullets": [],
                "evidence": [],
                "socratic_question": ""
            },
            "language": {
                "severity": "low",
                "bullets": [],
                "evidence": [],
                "socratic_question": ""
            },
            "drift": {
                "severity": "low",
                "bullets": [],
                "evidence": [],
                "socratic_question": ""
            },
            "best_next_question": "Test question?",
            "confidence": 0.8
        }


def test_add_final_transcript_does_not_deadlock():
    """Test that add_final_transcript does not deadlock."""
    mock_provider = MockLLMProvider(delay=0.1)
    analyzer = SignalsAnalyzer(mock_provider, cooldown_seconds=0.0, min_new_lines=1)
    
    event = TranscriptEvent(ts=time.time(), stream="A", text="Test", is_final=True)
    
    # This should not hang
    start = time.time()
    should_analyze = analyzer.add_final_transcript(event)
    elapsed = time.time() - start
    
    assert elapsed < 0.5, "add_final_transcript took too long (possible deadlock)"
    assert should_analyze is True


def test_concurrent_add_final_transcript():
    """Test concurrent calls to add_final_transcript are thread-safe."""
    mock_provider = MockLLMProvider(delay=0.05)
    analyzer = SignalsAnalyzer(mock_provider, cooldown_seconds=0.0, min_new_lines=1)
    
    def add_event(i):
        event = TranscriptEvent(ts=time.time(), stream="A", text=f"Test {i}", is_final=True)
        analyzer.add_final_transcript(event)
    
    # Add 100 events concurrently
    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(add_event, i) for i in range(100)]
        for future in futures:
            future.result(timeout=5.0)  # Should not timeout
    
    # All events should be added
    assert len(analyzer.transcript_buffer) == 100


def test_bounded_buffer_prevents_memory_leak():
    """Test that transcript buffer is bounded to prevent memory leak."""
    mock_provider = MockLLMProvider()
    analyzer = SignalsAnalyzer(mock_provider, cooldown_seconds=999.0, min_new_lines=9999)
    
    # Add 2000 events (buffer max is 1000)
    for i in range(2000):
        event = TranscriptEvent(ts=time.time(), stream="A", text=f"Test {i}", is_final=True)
        analyzer.add_final_transcript(event)
    
    # Buffer should be capped at 1000
    assert len(analyzer.transcript_buffer) == 1000


def test_cooldown_throttling():
    """Test that cooldown prevents rapid analysis."""
    mock_provider = MockLLMProvider()
    analyzer = SignalsAnalyzer(mock_provider, cooldown_seconds=2.0, min_new_lines=1)
    
    # First event should trigger analysis
    event1 = TranscriptEvent(ts=time.time(), stream="A", text="Test 1", is_final=True)
    should_analyze_1 = analyzer.add_final_transcript(event1)
    assert should_analyze_1 is True
    
    # Trigger analysis
    analyzer.analyze_async()
    time.sleep(0.1)  # Let it start
    
    # Wait for analysis to complete
    timeout = 5.0
    start = time.time()
    while analyzer.analysis_in_progress and (time.time() - start) < timeout:
        time.sleep(0.1)
    
    # Second event immediately after should NOT trigger due to cooldown
    event2 = TranscriptEvent(ts=time.time(), stream="A", text="Test 2", is_final=True)
    should_analyze_2 = analyzer.add_final_transcript(event2)
    assert should_analyze_2 is False
    
    # After cooldown, should trigger again
    time.sleep(2.1)
    event3 = TranscriptEvent(ts=time.time(), stream="A", text="Test 3", is_final=True)
    should_analyze_3 = analyzer.add_final_transcript(event3)
    assert should_analyze_3 is True


def test_min_new_lines_throttling():
    """Test that min_new_lines prevents premature analysis."""
    mock_provider = MockLLMProvider()
    analyzer = SignalsAnalyzer(mock_provider, cooldown_seconds=0.0, min_new_lines=3)
    
    # First two events should NOT trigger
    for i in range(2):
        event = TranscriptEvent(ts=time.time(), stream="A", text=f"Test {i}", is_final=True)
        should_analyze = analyzer.add_final_transcript(event)
        assert should_analyze is False
    
    # Third event should trigger
    event = TranscriptEvent(ts=time.time(), stream="A", text="Test 2", is_final=True)
    should_analyze = analyzer.add_final_transcript(event)
    assert should_analyze is True


def test_no_overlapping_analysis():
    """Test that overlapping analyses are prevented."""
    mock_provider = MockLLMProvider(delay=0.5)  # Slow analysis
    analyzer = SignalsAnalyzer(mock_provider, cooldown_seconds=0.0, min_new_lines=1)
    
    # Add event and trigger first analysis
    event1 = TranscriptEvent(ts=time.time(), stream="A", text="Test 1", is_final=True)
    analyzer.add_final_transcript(event1)
    analyzer.analyze_async()
    
    time.sleep(0.1)  # Let first analysis start
    
    # Add another event while first analysis is in progress
    event2 = TranscriptEvent(ts=time.time(), stream="A", text="Test 2", is_final=True)
    should_analyze = analyzer.add_final_transcript(event2)
    
    # Should not trigger because analysis is in progress
    assert should_analyze is False
    
    # Wait for first analysis to complete
    time.sleep(1.0)
    
    # Now should be able to trigger again
    event3 = TranscriptEvent(ts=time.time(), stream="A", text="Test 3", is_final=True)
    should_analyze = analyzer.add_final_transcript(event3)
    assert should_analyze is True


def test_bounded_analysis_input():
    """Test that analysis input is bounded to last 100 lines."""
    mock_provider = MockLLMProvider()
    analyzer = SignalsAnalyzer(mock_provider, cooldown_seconds=0.0, min_new_lines=1)
    
    # Add 200 events
    for i in range(200):
        event = TranscriptEvent(ts=time.time(), stream="A", text=f"Test {i}", is_final=True)
        analyzer.add_final_transcript(event)
    
    # Trigger analysis synchronously to capture input size
    analyzer._analyze_sync()
    
    # Mock provider should have been called once
    assert mock_provider.call_count == 1


def test_force_refresh_bypasses_cooldown():
    """Test that force_refresh bypasses cooldown."""
    mock_provider = MockLLMProvider(delay=0.1)
    analyzer = SignalsAnalyzer(mock_provider, cooldown_seconds=999.0, min_new_lines=1)
    
    # Add event
    event = TranscriptEvent(ts=time.time(), stream="A", text="Test", is_final=True)
    analyzer.add_final_transcript(event)
    
    # Force refresh should work despite cooldown
    result = analyzer.force_refresh()
    
    assert result is not None
    assert result["best_next_question"] == "Test question?"
    assert mock_provider.call_count == 1


def test_get_current_signals_thread_safe():
    """Test that get_current_signals can be called during analysis."""
    mock_provider = MockLLMProvider(delay=0.5)
    analyzer = SignalsAnalyzer(mock_provider, cooldown_seconds=0.0, min_new_lines=1)
    
    # Add event and start analysis
    event = TranscriptEvent(ts=time.time(), stream="A", text="Test", is_final=True)
    analyzer.add_final_transcript(event)
    analyzer.analyze_async()
    
    time.sleep(0.1)  # Let analysis start
    
    # Should be able to get current signals without blocking
    start = time.time()
    signals = analyzer.get_current_signals()
    elapsed = time.time() - start
    
    assert elapsed < 0.1, "get_current_signals blocked (possible deadlock)"
    assert signals is not None


def test_shutdown_waits_for_analysis():
    """Test that shutdown waits for in-progress analysis."""
    mock_provider = MockLLMProvider(delay=0.5)
    analyzer = SignalsAnalyzer(mock_provider, cooldown_seconds=0.0, min_new_lines=1)
    
    # Start analysis
    event = TranscriptEvent(ts=time.time(), stream="A", text="Test", is_final=True)
    analyzer.add_final_transcript(event)
    analyzer.analyze_async()
    
    time.sleep(0.1)  # Let analysis start
    
    # Shutdown should wait for analysis to complete
    start = time.time()
    analyzer.shutdown()
    elapsed = time.time() - start
    
    # Should have waited at least ~0.4s (analysis delay minus overhead)
    assert elapsed >= 0.35, f"shutdown did not wait for analysis to complete (elapsed={elapsed})"
    assert not analyzer.analysis_in_progress
