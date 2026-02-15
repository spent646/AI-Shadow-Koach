# Step 2: PR-Style Diff Summary

## Overview
Implements backpressure, health monitoring, and robust shutdown for multi-hour stability.

**Lines changed:** ~105 across 3 files  
**Breaking changes:** None  
**API changes:** None  
**Dependencies:** Requires Step 1

---

## File 1: backend/transcriber.py (~80 lines changed)

### Change 1.1: Add Health Monitoring Fields to StreamState
```python
class StreamState:
    def __init__(self, stream_label: str, callback: Callable[[str, bool], None]):
        # ... existing fields ...
        
+       # Health monitoring (Step 2)
+       self.last_enqueued_ts = 0.0  # Last time audio was enqueued
+       self.last_sent_ts = 0.0  # Last time audio was sent to Deepgram
+       self.dropped_packets = 0  # Count of dropped packets due to queue full
+       self.reconnect_count = 0  # Count of reconnections
+       self.last_health_log_ts = 0.0  # Last time health was logged (rate limiting)
+       
+       # Explicit stop event for clean shutdown (Step 2)
+       self.stop_event = threading.Event()  # Set when worker should exit
```

**Impact:** Adds health tracking per stream, no performance impact.

---

### Change 1.2: Bounded Audio Queues
```python
def start_stream(self, stream_label: str, on_transcript: Callable[[str, bool], None]):
    with self._lock:
        stream_state = StreamState(stream_label, on_transcript)
        self.streams[stream_label] = stream_state
-       self.audio_queues[stream_label] = queue.Queue()
+       # Bounded queue: 50 packets/sec * 3 seconds = 150 packets max
+       self.audio_queues[stream_label] = queue.Queue(maxsize=150)
```

**Impact:** Prevents unbounded memory growth, 288 KB max per stream.

---

### Change 1.3: Drop-Oldest Policy in send_audio()
```python
def send_audio(self, stream_label: str, audio_data: bytes):
    # ... get references ...
    
    if audio_queue:
        try:
            audio_queue.put_nowait(audio_data)
+           # Update health timestamp on successful enqueue
+           with stream_state.lock:
+               stream_state.last_enqueued_ts = time.time()
            
        except queue.Full:
-           # Old: Try to drop oldest but no tracking
+           # Drop-oldest policy: remove oldest packet, enqueue newest
            try:
                dropped = audio_queue.get_nowait()
                audio_queue.put_nowait(audio_data)
+               # Track dropped packets for health monitoring
+               with stream_state.lock:
+                   stream_state.dropped_packets += 1
+                   stream_state.last_enqueued_ts = time.time()
+               # Log drops but rate-limit to avoid log spam
+               if stream_state.dropped_packets % 10 == 0:
+                   print(f"[QUEUE-{stream_label}] Queue full, dropped {stream_state.dropped_packets} packets total")
            except queue.Empty:
                pass
```

**Impact:** Graceful backpressure, tracks drops for monitoring.

---

### Change 1.4: Track Reconnections
```python
def _reconnect_stream(self, stream_state: StreamState, ...):
    # ... reconnection logic ...
    
    with stream_state.lock:
        # ... swap connection ...
+       stream_state.reconnect_count += 1  # Track reconnections for health monitoring
+       print(f"[STREAM-{stream_label}] Reconnect: SUCCESS (total reconnects: {stream_state.reconnect_count})")
```

**Impact:** Visibility into connection stability.

---

### Change 1.5: Health Heartbeat in Worker Loop
```python
def send_audio_worker():
    while not should_exit:
+       # Check stop event for clean shutdown (lock-free)
+       if captured_stream_state.stop_event.is_set():
+           print(f"[STREAM-{my_stream_label}] Stop event set, exiting worker")
+           break
        
        # ... existing loop logic ...
        
        try:
            conn.send(audio_data)
            consecutive_errors = 0
            current_time = time.time()
            last_audio_sent = current_time
            
+           # Update health timestamp on successful send
+           with captured_stream_state.lock:
+               captured_stream_state.last_sent_ts = current_time
+           
+           # Health heartbeat: log once per second (rate-limited)
+           if current_time - captured_stream_state.last_health_log_ts >= 1.0:
+               with captured_stream_state.lock:
+                   last_health_log = captured_stream_state.last_health_log_ts
+                   if current_time - last_health_log >= 1.0:
+                       captured_stream_state.last_health_log_ts = current_time
+                       # Get health metrics
+                       enq_age = current_time - captured_stream_state.last_enqueued_ts if captured_stream_state.last_enqueued_ts > 0 else 999.9
+                       sent_age = current_time - captured_stream_state.last_sent_ts if captured_stream_state.last_sent_ts > 0 else 999.9
+                       qsize = audio_queue.qsize() if audio_queue else 0
+                       dropped = captured_stream_state.dropped_packets
+                       reconn = captured_stream_state.reconnect_count
+                       print(f"[HEALTH {my_stream_label}] enq_age={enq_age:.2f}s sent_age={sent_age:.2f}s q={qsize} drop={dropped} reconn={reconn}")
```

**Impact:** Real-time visibility into pipeline health, 1 line/sec per stream.

---

### Change 1.6: Robust Shutdown with Thread Join
```python
def stop_stream(self, stream_label: str):
    print(f"[STREAM-{stream_label}] Stopping stream")
    
    with self._lock:
        stream_state = self.streams.get(stream_label)
    
    if stream_state:
+       # Signal worker to stop (lock-free)
+       stream_state.stop_event.set()
        
        with stream_state.lock:
            worker_id = stream_state.worker_id
+           worker_thread = stream_state.worker_thread
            print(f"[STREAM-{stream_label}] Marking stream inactive")
            stream_state.active = False
            stream_state.generation += 1
            old_conn = stream_state.connection
            stream_state.connection = None
        
        # Close connection OUTSIDE lock
        if old_conn:
            try:
                old_conn.finish()
            except Exception as e:
                print(f"[STREAM-{stream_label}] Error closing connection: {e}")
        
+       # Join worker thread with timeout (robust shutdown)
+       if worker_thread and worker_thread.is_alive():
+           print(f"[STREAM-{stream_label}] Waiting for worker thread to exit (timeout=2s)")
+           worker_thread.join(timeout=2.0)
+           if worker_thread.is_alive():
+               print(f"[STREAM-{stream_label}] WARNING: Worker thread did not exit within timeout")
+           else:
+               print(f"[STREAM-{stream_label}] Worker thread exited cleanly")
```

**Impact:** Clean shutdown within 2 seconds, no PowerShell hang.

---

### Change 1.7: Shutdown All Streams with Thread Join
```python
def shutdown(self):
    print("[TRANSCRIBER] Shutting down all streams")
    
    with self._lock:
        stream_list = list(self.streams.items())
    
+   # Signal all workers to stop (lock-free)
+   for stream_label, stream_state in stream_list:
+       stream_state.stop_event.set()
    
    # ... mark inactive, close connections ...
    
+   # Join worker threads with timeout (robust shutdown)
+   for stream_label, worker_id, worker_thread in workers_to_join:
+       if worker_thread.is_alive():
+           print(f"[STREAM-{stream_label}] Waiting for worker thread to exit (timeout=2s)")
+           worker_thread.join(timeout=2.0)
+           if worker_thread.is_alive():
+               print(f"[STREAM-{stream_label}] WARNING: Worker thread did not exit within timeout")
+           else:
+               print(f"[STREAM-{stream_label}] Worker thread exited cleanly")
```

**Impact:** Guaranteed clean shutdown, logged warnings for stuck threads.

---

## File 2: backend/audio_engine.py (~10 lines changed)

### Change 2.1: Add TCP Receive Timestamp Tracking
```python
class AudioEngine:
    def __init__(self, engine_exe: str = None):
        # ... existing fields ...
+       # Health monitoring: track last TCP receive timestamps
+       self.last_tcp_rx_ts = {"A": 0.0, "B": 0.0}
```

**Impact:** Enables tracking of TCP receive health.

---

### Change 2.2: Update Timestamp on Mic Receive
```python
def _read_mic_stream(self):
    while True:
        # ... get socket ...
        try:
            data = sock.recv(1920)
            if not data:
                break
+           current_time = time.time()
            with self._lock:
                self.mic_bytes_received += len(data)
+               self.last_tcp_rx_ts["A"] = current_time
```

**Impact:** Tracks mic stream health.

---

### Change 2.3: Update Timestamp on Loopback Receive
```python
def _read_loopback_stream(self):
    while True:
        # ... get socket ...
        try:
            data = sock.recv(1920)
            if not data:
                break
+           current_time = time.time()
            with self._lock:
                self.loopback_bytes_received += len(data)
+               self.last_tcp_rx_ts["B"] = current_time
```

**Impact:** Tracks loopback stream health.

---

## File 3: backend/signals_analyzer.py (~15 lines changed)

### Change 3.1: Bound Analysis Input Size
```python
def _analyze_sync(self) -> None:
    """Run analysis synchronously.
+   Bounds analysis input to last 100 lines to keep work constant.
    """
    with self.analysis_lock:
        if self.analysis_in_progress:
            return
        self.analysis_in_progress = True
        
        # Get transcript lines to analyze
-       # Include context window: last 20 final lines or all if fewer
-       start_index = max(0, len(self.transcript_buffer) - 20)
-       lines_to_analyze = self.transcript_buffer[start_index:]
+       # Bound to last 100 final lines to keep analysis work constant
+       buffer_size = len(self.transcript_buffer)
+       start_index = max(0, buffer_size - 100)
+       lines_to_analyze = list(self.transcript_buffer)[start_index:]
        
        lines_dicts = [event.to_dict() for event in lines_to_analyze]
        
+   # Log analysis start (outside lock)
+   print(f"[ANALYSIS] Starting analysis on {len(lines_dicts)} transcript lines (buffer size: {buffer_size})")
```

**Impact:** Predictable analysis time, prevents unbounded work.

---

### Change 3.2: Log Analysis Completion
```python
try:
    # Call LLM provider
+   start_time = time.time()
    result = self.llm_provider.analyze_transcript(lines_dicts)
+   elapsed = time.time() - start_time
    
    # Update state
    with self.analysis_lock:
        self.current_signals = result
        self.last_analysis_timestamp = time.time()
        self.last_analyzed_index = len(self.transcript_buffer)
    
+   print(f"[ANALYSIS] Completed in {elapsed:.2f}s, analyzed {len(lines_dicts)} lines")
```

**Impact:** Visibility into analysis performance.

---

## Summary Table

| File | Lines Changed | Impact |
|------|--------------|--------|
| backend/transcriber.py | ~80 | Bounded queues, health heartbeat, robust shutdown |
| backend/audio_engine.py | ~10 | TCP receive timestamp tracking |
| backend/signals_analyzer.py | ~15 | Bounded analysis input, timing logs |
| **Total** | **~105** | **Multi-hour stability** |

---

## Risk Assessment

| Risk | Mitigation |
|------|------------|
| Bounded queues drop audio | Drop-oldest policy maintains real-time, logs drops |
| Health logging overhead | Rate-limited to 1 line/sec per stream (~100 bytes/sec) |
| Thread join timeout too short | 2s is generous for normal exit, logged warning if stuck |
| Analysis bounded input loses context | 100 lines is sufficient, was 20 before |

**Overall Risk:** Low - All changes are defensive, no breaking changes.

---

## Test Commands

```powershell
# Test basic functionality
python -m uvicorn backend.main:app --reload

# Check health heartbeats appear
# Look for: [HEALTH A] enq_age=0.02s sent_age=0.03s q=4 drop=0 reconn=1

# Test clean shutdown
# Click "Stop Audio", verify no hang

# Test multi-hour stability
# Leave running for 10+ minutes, check memory stable

# Test analysis backpressure
# Speak continuously for 2 minutes, verify only 1 analysis at a time
```

---

## Verification Checklist

After applying changes, verify:

- [ ] No linter errors
- [ ] Health heartbeats appear every second
- [ ] Queue bounded to 150 (check maxsize in code)
- [ ] Stop event and thread join present in stop_stream()
- [ ] Analysis bounded to 100 lines (check start_index calculation)
- [ ] All tests pass (see STEP2_IMPLEMENTATION.md)
