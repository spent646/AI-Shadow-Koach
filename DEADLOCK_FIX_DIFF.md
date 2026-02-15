# Deadlock Fix - Exact Changes

## Problem Statement
Production deadlock caused by:
1. **Lock-held-while-calling-callback** in `transcriber.py`
2. **Re-entrant lock acquisition** in `signals_analyzer.py`

## Changes Made

### File 1: `backend/transcriber.py`

**Line 236-258: Fixed `on_message()` callback to release lock before calling user code**

```diff
             def on_message(*args, **kwargs):
                 result = kwargs.get('result')
                 if result and result.channel and result.channel.alternatives:
                     sentence = result.channel.alternatives[0].transcript
                     if sentence:
                         is_final = result.is_final
-                        # Use per-stream lock for active check and update counters
+                        # CRITICAL FIX: Check active and get callback UNDER lock, then call OUTSIDE lock
+                        # This prevents deadlock when callback acquires other locks
                         with captured_stream_state.lock:
-                            if captured_stream_state.active:
-                                captured_stream_state.callback(sentence, is_final)
-                                # Update transcript received counter and timestamp (Requirement 1)
-                                captured_stream_state.transcripts_received_count += 1
-                                captured_stream_state.last_transcript_ts = time.time()
+                            if not captured_stream_state.active:
+                                return
+                            callback_ref = captured_stream_state.callback
+                            # Update counters while we have the lock
+                            captured_stream_state.transcripts_received_count += 1
+                            captured_stream_state.last_transcript_ts = time.time()
+                        
+                        # Call user callback OUTSIDE lock to prevent deadlock
+                        try:
+                            callback_ref(sentence, is_final)
+                        except Exception as e:
+                            print(f"[STREAM-{captured_stream_state.stream_label}] Error in user callback: {e}")
```

**Why this fixes the deadlock:**
- Before: Thread holds `stream_state.lock` → calls user callback → callback acquires `analysis_lock` → DEADLOCK with other threads waiting for `stream_state.lock`
- After: Thread acquires `stream_state.lock` → copies callback reference → releases lock → calls callback → no lock held during callback

### File 2: `backend/signals_analyzer.py`

**Line 40-91: Fixed re-entrant lock acquisition**

```diff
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
             
-            # Check if we should trigger analysis
-            return self.should_analyze()
+            # CRITICAL FIX: Call should_analyze_locked() since we already hold the lock
+            # This prevents re-entrant lock acquisition (would deadlock with threading.Lock)
+            return self._should_analyze_locked()
     
     def should_analyze(self) -> bool:
         """Check if analysis should be triggered based on throttling rules.
         
         Returns:
             True if analysis should run, False otherwise
         """
         with self.analysis_lock:
-            # Don't analyze if already in progress
-            if self.analysis_in_progress:
-                print("[ANALYSIS] Skipped: analysis already in progress")
-                return False
-            
-            # Check cooldown
-            time_since_last = time.time() - self.last_analysis_timestamp
-            if time_since_last < self.cooldown_seconds:
-                remaining = self.cooldown_seconds - time_since_last
-                print(f"[ANALYSIS] Skipped: cooldown active ({remaining:.1f}s remaining)")
-                return False
-            
-            # Check minimum new lines
-            buffer_size = len(self.transcript_buffer)
-            new_lines = buffer_size - self.last_analyzed_index
-            if new_lines < self.min_new_lines:
-                print(f"[ANALYSIS] Skipped: insufficient new lines ({new_lines}/{self.min_new_lines})")
-                return False
-            
-            # All checks passed
-            print(f"[ANALYSIS] Triggered: cooldown expired, {new_lines} new lines")
-            return True
+            return self._should_analyze_locked()
+    
+    def _should_analyze_locked(self) -> bool:
+        """Internal version of should_analyze that assumes lock is already held.
+        
+        Returns:
+            True if analysis should run, False otherwise
+        """
+        # Don't analyze if already in progress
+        if self.analysis_in_progress:
+            print("[ANALYSIS] Skipped: analysis already in progress")
+            return False
+        
+        # Check cooldown
+        time_since_last = time.time() - self.last_analysis_timestamp
+        if time_since_last < self.cooldown_seconds:
+            remaining = self.cooldown_seconds - time_since_last
+            print(f"[ANALYSIS] Skipped: cooldown active ({remaining:.1f}s remaining)")
+            return False
+        
+        # Check minimum new lines
+        buffer_size = len(self.transcript_buffer)
+        new_lines = buffer_size - self.last_analyzed_index
+        if new_lines < self.min_new_lines:
+            print(f"[ANALYSIS] Skipped: insufficient new lines ({new_lines}/{self.min_new_lines})")
+            return False
+        
+        # All checks passed
+        print(f"[ANALYSIS] Triggered: cooldown expired, {new_lines} new lines")
+        return True
```

**Why this fixes the deadlock:**
- Before: `add_final_transcript()` holds lock → calls `should_analyze()` → tries to acquire lock AGAIN → DEADLOCK (Python's `threading.Lock` is not re-entrant)
- After: Split into public API (`should_analyze()` acquires lock) and internal (`_should_analyze_locked()` assumes lock held)

## Test Results

**Stress Test:** `test_deadlock_stress.py`
- Duration: 60 seconds
- Transcripts processed: 2949 (49.15/sec)
- Analyzer calls: 983
- Transcript age: 0.02s (stayed healthy throughout)
- Errors: 0
- **Result: PASS - No deadlock detected**

## Verification Commands

```powershell
# Run stress test (3 minutes)
python test_deadlock_stress.py 180

# Run production app and speak for 5+ minutes
python -m backend.main
# Open browser to http://localhost:8000
# Click "Start Audio" and speak continuously

# Expected: Transcripts continue flowing, no freezes
```

## Files Changed
1. `backend/transcriber.py` - Lines 236-258
2. `backend/signals_analyzer.py` - Lines 40-91
3. `test_deadlock_stress.py` - NEW (verification script)
4. `DEADLOCK_FIX_COMPLETE.md` - NEW (documentation)
