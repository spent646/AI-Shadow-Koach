"""Signals analyzer with throttling for 4 signals Socratic coaching."""

import time
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional
from backend.models import TranscriptEvent


class SignalsAnalyzer:
    """Manages 4 signals analysis with throttling and state tracking."""
    
    def __init__(self, llm_provider, cooldown_seconds: float = 5.0, min_new_lines: int = 1):
        """Initialize the signals analyzer.
        
        Args:
            llm_provider: LLM provider instance (e.g., GeminiProvider)
            cooldown_seconds: Minimum seconds between analyses
            min_new_lines: Minimum new final lines before triggering analysis
        """
        self.llm_provider = llm_provider
        self.cooldown_seconds = cooldown_seconds
        self.min_new_lines = min_new_lines
        
        # State tracking with bounded buffer (prevents memory leak)
        self.transcript_buffer = deque(maxlen=1000)  # Last 1000 transcript events
        self.last_analysis_timestamp: float = 0.0
        self.last_analyzed_index: int = 0
        self.current_signals: Optional[Dict] = None
        self.analysis_lock = threading.Lock()
        self.analysis_in_progress = False
        
        # Thread pool for analysis (max 2 concurrent, prevents unbounded thread spawning)
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="Analysis")
        
        # Initialize with placeholder
        self.current_signals = self._get_initial_signals()
    
    def add_final_transcript(self, event: TranscriptEvent) -> bool:
        """Add a final transcript event to the buffer.
        
        Args:
            event: Final transcript event
            
        Returns:
            True if analysis should be triggered, False otherwise
        """
        with self.analysis_lock:
            self.transcript_buffer.append(event)
            print(f"[FINAL] Stream {event.stream}: {event.text[:50]}{'...' if len(event.text) > 50 else ''}")
            
            # CRITICAL FIX: Call should_analyze_locked() since we already hold the lock
            # This prevents re-entrant lock acquisition (would deadlock with threading.Lock)
            return self._should_analyze_locked()
    
    def should_analyze(self) -> bool:
        """Check if analysis should be triggered based on throttling rules.
        
        Returns:
            True if analysis should run, False otherwise
        """
        with self.analysis_lock:
            return self._should_analyze_locked()
    
    def _should_analyze_locked(self) -> bool:
        """Internal version of should_analyze that assumes lock is already held.
        
        Returns:
            True if analysis should run, False otherwise
        """
        # Don't analyze if already in progress
        if self.analysis_in_progress:
            print("[ANALYSIS] Skipped: analysis already in progress")
            return False
        
        # Check cooldown
        time_since_last = time.time() - self.last_analysis_timestamp
        if time_since_last < self.cooldown_seconds:
            remaining = self.cooldown_seconds - time_since_last
            print(f"[ANALYSIS] Skipped: cooldown active ({remaining:.1f}s remaining)")
            return False
        
        # Check minimum new lines
        buffer_size = len(self.transcript_buffer)
        new_lines = buffer_size - self.last_analyzed_index
        if new_lines < self.min_new_lines:
            print(f"[ANALYSIS] Skipped: insufficient new lines ({new_lines}/{self.min_new_lines})")
            return False
        
        # All checks passed
        print(f"[ANALYSIS] Triggered: cooldown expired, {new_lines} new lines")
        return True
    
    def analyze_async(self) -> None:
        """Run analysis in background thread pool.
        
        Uses ThreadPoolExecutor to avoid unbounded thread spawning.
        Guards against overlapping analyses.
        """
        with self.analysis_lock:
            if self.analysis_in_progress:
                print("[ANALYSIS] Skipped: analysis already in progress (prevent overlap)")
                return
        
        # Submit to thread pool instead of spawning new thread
        self.executor.submit(self._analyze_sync)
    
    def _analyze_sync(self) -> None:
        """Run analysis synchronously (called by background thread).
        
        Bounds analysis input to last 100 lines to keep work constant.
        """
        with self.analysis_lock:
            if self.analysis_in_progress:
                return
            self.analysis_in_progress = True
            
            # Get transcript lines to analyze
            # Bound to last 100 final lines to keep analysis work constant
            # Prevents unbounded growth of analysis time
            buffer_size = len(self.transcript_buffer)
            start_index = max(0, buffer_size - 100)
            lines_to_analyze = list(self.transcript_buffer)[start_index:]
            
            # Convert to dict format for LLM
            lines_dicts = [event.to_dict() for event in lines_to_analyze]
            
        # Log analysis start (outside lock)
        print(f"[ANALYSIS] Starting analysis on {len(lines_dicts)} transcript lines (buffer size: {buffer_size})")
        
        try:
            # Call LLM provider
            start_time = time.time()
            result = self.llm_provider.analyze_transcript(lines_dicts)
            elapsed = time.time() - start_time
            
            # Update state
            with self.analysis_lock:
                self.current_signals = result
                self.last_analysis_timestamp = time.time()
                self.last_analyzed_index = len(self.transcript_buffer)
            
            print(f"[ANALYSIS] Completed in {elapsed:.2f}s, analyzed {len(lines_dicts)} lines")
                
        except Exception as e:
            print(f"[ANALYSIS] Error during analysis: {e}")
            import traceback
            traceback.print_exc()
        finally:
            with self.analysis_lock:
                self.analysis_in_progress = False
    
    def force_refresh(self) -> Dict:
        """Force immediate analysis, bypassing cooldown.
        
        Returns:
            Updated signals dict
        """
        print("[ANALYSIS] Force refresh requested")
        
        with self.analysis_lock:
            # Wait if analysis already in progress
            if self.analysis_in_progress:
                print("[ANALYSIS] Waiting for current analysis to complete...")
        
        # Wait for any in-progress analysis
        max_wait = 10  # seconds
        waited = 0
        while self.analysis_in_progress and waited < max_wait:
            time.sleep(0.1)
            waited += 0.1
        
        with self.analysis_lock:
            if self.analysis_in_progress:
                return self.current_signals or self._get_initial_signals()
            
            # Reset cooldown timestamp to allow immediate analysis
            self.last_analysis_timestamp = 0.0
            
            # Get lines to analyze
            start_index = max(0, len(self.transcript_buffer) - 20)
            lines_to_analyze = self.transcript_buffer[start_index:]
            
            if not lines_to_analyze:
                print("[ANALYSIS] No transcript lines to analyze")
                return self.current_signals or self._get_initial_signals()
            
            lines_dicts = [event.to_dict() for event in lines_to_analyze]
            self.analysis_in_progress = True
        
        try:
            # Call LLM provider
            result = self.llm_provider.analyze_transcript(lines_dicts)
            
            # Update state
            with self.analysis_lock:
                self.current_signals = result
                self.last_analysis_timestamp = time.time()
                self.last_analyzed_index = len(self.transcript_buffer)
                
            return result
        except Exception as e:
            print(f"[ANALYSIS] Error during force refresh: {e}")
            import traceback
            traceback.print_exc()
            return self.current_signals or self._get_initial_signals()
        finally:
            with self.analysis_lock:
                self.analysis_in_progress = False
    
    def get_current_signals(self) -> Dict:
        """Get cached signals.
        
        Returns:
            Current signals dict (cached from last analysis)
        """
        with self.analysis_lock:
            return self.current_signals or self._get_initial_signals()
    
    def shutdown(self) -> None:
        """Shutdown the analyzer and cleanup resources.
        
        Closes the thread pool executor gracefully.
        """
        print("[ANALYSIS] Shutting down analyzer")
        with self.analysis_lock:
            # Mark as shutting down
            pass
        
        # Shutdown executor (wait for in-flight analyses to complete)
        self.executor.shutdown(wait=True, timeout=10)
        print("[ANALYSIS] Shutdown complete")
    
    def _get_initial_signals(self) -> Dict:
        """Get initial placeholder signals.
        
        Returns:
            Placeholder signals dict
        """
        return {
            "reasoning": {
                "severity": "low",
                "bullets": ["Waiting for conversation to begin..."],
                "evidence": [],
                "socratic_question": "What topic would you like to explore?"
            },
            "accountability": {
                "severity": "low",
                "bullets": ["No conversation yet"],
                "evidence": [],
                "socratic_question": "What questions need answering?"
            },
            "language": {
                "severity": "low",
                "bullets": ["No conversation yet"],
                "evidence": [],
                "socratic_question": "What terms need definition?"
            },
            "drift": {
                "severity": "low",
                "bullets": ["No conversation yet"],
                "evidence": [],
                "socratic_question": "What is the main focus?"
            },
            "best_next_question": "Start speaking to begin the analysis.",
            "confidence": 0.0
        }
