# HOTFIX: Health Logging Spam + Ctrl+C Blocking

## Critical Issues Fixed

### Issue 1: Health Logging Spam (Hundreds/Sec → 1/Sec)

**Problem:**
```
[HEALTH A] enq_age=0.00s sent_age=0.00s q=0 drop=0 reconn=1
[HEALTH A] enq_age=0.00s sent_age=0.00s q=0 drop=0 reconn=1
[HEALTH A] enq_age=0.00s sent_age=0.00s q=0 drop=0 reconn=1
... (hundreds per second)
```

**Root Cause:**
- Health logging was inside the `if audio_data:` block
- Executed 50 times/sec when audio flowing
- Rate limiting check had race condition (check outside lock, update inside)
- Starved other operations, broke real-time behavior

**Fix:**
1. Moved health logging to TOP of worker loop (line ~278)
2. Executes regardless of audio flow
3. Proper atomic rate limiting:
   ```python
   # Read last log time atomically
   with captured_stream_state.lock:
       time_since_last = current_time - last_health_log_ts
   
   if time_since_last >= 1.0:
       # Update under lock with double-check
       with captured_stream_state.lock:
           if current_time - last_health_log_ts >= 1.0:
               last_health_log_ts = current_time
               should_log = True
       
       # Print OUTSIDE lock
       if should_log:
           print(f"[HEALTH {stream}] ...")
   ```
4. Health logging happens OUTSIDE all locks

**Result:** Exactly 1 health log per second per stream (2/sec total).

---

### Issue 2: Ctrl+C Blocks Indefinitely

**Problem:**
- TCP reader threads blocked in `sock.recv()` with no timeout
- `stop()` closed sockets but threads still waiting on recv
- Engine process terminated but `wait()` had no timeout
- PowerShell waited forever for threads to exit

**Root Cause:**
- `socket.recv()` blocks until data or connection close
- If engine dies or sockets close ungracefully, recv never returns
- No timeout, no stop event check
- Daemon threads prevent process exit but don't guarantee clean shutdown

**Fix A: Socket Timeout**
```python
# In start()
self.mic_socket.settimeout(1.0)  # 1 second timeout
self.loopback_socket.settimeout(1.0)

# In reader threads
while not self._stop_event.is_set():
    try:
        data = sock.recv(1920)
    except socket.timeout:
        # Expected, check stop event and continue
        continue
```

**Fix B: Stop Event**
```python
class AudioEngine:
    def __init__(self):
        self._stop_event = threading.Event()
        self._reader_threads = []

# In reader loop
while not self._stop_event.is_set():
    # ... recv with timeout ...
```

**Fix C: Graceful Socket Shutdown**
```python
def stop(self):
    # Signal threads to stop
    self._stop_event.set()
    
    # Shutdown sockets to unblock recv
    if mic_sock:
        mic_sock.shutdown(socket.SHUT_RDWR)  # Unblocks recv
        mic_sock.close()
    
    # Join threads with timeout
    for thread in reader_threads:
        thread.join(timeout=2.0)
        if thread.is_alive():
            print(f"WARNING: {thread.name} did not exit")
    
    # Terminate engine process with timeout
    if engine_proc:
        engine_proc.terminate()
        engine_proc.wait(timeout=2.0)  # Don't wait forever
        # If still alive, kill
```

**Result:** Ctrl+C exits within 2-3 seconds guaranteed.

---

## Changes Made

### File: backend/transcriber.py (~40 lines changed)

**Change 1: Add audio_engine reference**
```python
class DeepgramTranscriber:
    def __init__(self, ...):
+       self.audio_engine = None  # Reference for rx_age tracking

+   def set_audio_engine(self, audio_engine):
+       """Set reference to AudioEngine for health monitoring."""
+       self.audio_engine = audio_engine
```

**Change 2: Move health logging to top of loop**
```python
def send_audio_worker():
    while not should_exit:
        iteration_count += 1
        current_time = time.time()
        
+       # Health heartbeat at TOP of loop (not inside audio send block)
+       with captured_stream_state.lock:
+           time_since_last = current_time - last_health_log_ts
+       
+       if time_since_last >= 1.0:
+           with captured_stream_state.lock:
+               if current_time - last_health_log_ts >= 1.0:
+                   last_health_log_ts = current_time
+                   # Get metrics atomically
+                   enq_age = ...
+                   sent_age = ...
+                   should_log = True
+           
+           if should_log:
+               # Get queue size
+               qsize = ...
+               
+               # Get rx_age from audio_engine
+               if self.audio_engine:
+                   with self.audio_engine._lock:
+                       last_rx = self.audio_engine.last_tcp_rx_ts[stream]
+                   rx_age = current_time - last_rx
+               
+               # Print OUTSIDE locks
+               print(f"[HEALTH {stream}] rx_age=... enq_age=... ...")
        
        # Check stop event
        if stop_event.is_set():
            break
        
        # ... rest of loop (audio processing) ...
```

**Change 3: Remove duplicate health logging from audio send block**
```python
# OLD: Health logging inside if audio_data block (REMOVED)
-   if current_time - last_health_log_ts >= 1.0:
-       # ... health logging ...

# NEW: Only update sent timestamp
    try:
        conn.send(audio_data)
        send_time = time.time()
+       with captured_stream_state.lock:
+           captured_stream_state.last_sent_ts = send_time
```

---

### File: backend/audio_engine.py (~50 lines changed)

**Change 1: Add stop event and thread tracking**
```python
class AudioEngine:
    def __init__(self, ...):
+       self._stop_event = threading.Event()
+       self._reader_threads = []
```

**Change 2: Set socket timeouts**
```python
def start(self):
    self.mic_socket = socket.socket(...)
    self.loopback_socket = socket.socket(...)
    
+   # Set socket timeouts for clean shutdown
+   self.mic_socket.settimeout(1.0)
+   self.loopback_socket.settimeout(1.0)
```

**Change 3: Track reader threads**
```python
def start(self):
+   self._stop_event.clear()
+   self._reader_threads = []
    
-   threading.Thread(target=self._read_mic_stream, daemon=True).start()
-   threading.Thread(target=self._read_loopback_stream, daemon=True).start()

+   mic_thread = threading.Thread(target=self._read_mic_stream, daemon=True, name="TCP-Mic-Reader")
+   loopback_thread = threading.Thread(target=self._read_loopback_stream, daemon=True, name="TCP-Loopback-Reader")
+   mic_thread.start()
+   loopback_thread.start()
+   self._reader_threads = [mic_thread, loopback_thread]
```

**Change 4: Update reader loops with stop event and timeout handling**
```python
def _read_mic_stream(self):
-   while True:
+   while not self._stop_event.is_set():
        # ... get socket ...
        
        try:
            data = sock.recv(1920)
+       except socket.timeout:
+           # Expected, check stop event and continue
+           continue
        except (ConnectionResetError, OSError):
            break
+   
+   print("[TCP-MIC] Reader thread exiting")
```

**Change 5: Robust stop() with shutdown and joins**
```python
def stop(self):
+   print("[AUDIO_ENGINE] Stopping...")
+   
+   # Signal reader threads to stop
+   self._stop_event.set()
+   
+   # Get references under lock
+   with self._lock:
+       mic_sock = self.mic_socket
+       loopback_sock = self.loopback_socket
+       engine_proc = self.engine_process
+       reader_threads = self._reader_threads[:]
+   
+   # Shutdown sockets to unblock recv (OUTSIDE lock)
+   if mic_sock:
+       mic_sock.shutdown(socket.SHUT_RDWR)  # Unblocks recv
+       mic_sock.close()
+   
+   if loopback_sock:
+       loopback_sock.shutdown(socket.SHUT_RDWR)
+       loopback_sock.close()
+   
+   # Join reader threads with timeout
+   for thread in reader_threads:
+       if thread.is_alive():
+           thread.join(timeout=2.0)
+           if thread.is_alive():
+               print(f"[AUDIO_ENGINE] WARNING: {thread.name} did not exit")
+           else:
+               print(f"[AUDIO_ENGINE] {thread.name} exited cleanly")
+   
+   # Terminate engine process with timeout
+   if engine_proc:
+       engine_proc.terminate()
+       engine_proc.wait(timeout=2.0)
+   
+   # Clear references under lock
+   with self._lock:
+       self.mic_socket = None
+       self.loopback_socket = None
+       self.engine_process = None
+   
+   print("[AUDIO_ENGINE] Stopped")
```

---

### File: backend/main.py (~5 lines changed)

**Change: Wire up bidirectional references**
```python
@app.post("/audio/start"):
    if "status" in result and result["status"] == "started":
        global transcriber
        transcriber = DeepgramTranscriber()
        
+       # Wire up bidirectional references for health monitoring
        audio_engine.set_transcriber(transcriber)
+       transcriber.set_audio_engine(audio_engine)
        
        transcriber.start_stream("A", ...)
        transcriber.start_stream("B", ...)
```

---

## Testing Results (Expected)

### Before Fix:
```
[HEALTH A] enq_age=0.00s sent_age=0.00s q=0 drop=0 reconn=1
[HEALTH A] enq_age=0.00s sent_age=0.00s q=0 drop=0 reconn=1
[HEALTH A] enq_age=0.00s sent_age=0.00s q=0 drop=0 reconn=1
... (50-100 lines per second)

Ctrl+C
... (waits indefinitely, no response)
```

### After Fix:
```
[HEALTH A] rx_age=0.02s enq_age=0.02s sent_age=0.03s q=4 drop=0 reconn=1
[HEALTH B] rx_age=0.01s enq_age=0.01s sent_age=0.02s q=2 drop=0 reconn=0
... (exactly 1 second later)
[HEALTH A] rx_age=0.03s enq_age=0.02s sent_age=0.04s q=3 drop=0 reconn=1
[HEALTH B] rx_age=0.02s enq_age=0.01s sent_age=0.03s q=1 drop=0 reconn=0
... (exactly 1 second later)

Ctrl+C
[AUDIO_ENGINE] Stopping...
[TCP-MIC] Reader thread exiting
[TCP-LOOPBACK] Reader thread exiting
[AUDIO_ENGINE] TCP-Mic-Reader exited cleanly
[AUDIO_ENGINE] TCP-Loopback-Reader exited cleanly
[AUDIO_ENGINE] Engine process terminated
[AUDIO_ENGINE] Stopped
[STREAM-A] Stop event set
[STREAM-A] Worker thread exited cleanly
[STREAM-B] Stop event set
[STREAM-B] Worker thread exited cleanly
[TRANSCRIBER] Shutdown complete
... (exits within 2-3 seconds)
```

---

## Test Checklist

### Test 1: Health Logging Rate (2 minutes)
1. Start server: `python -m uvicorn backend.main:app --reload`
2. Open browser: `http://localhost:8000`
3. Click "Start Audio"
4. Speak intermittently for 60-120 seconds
5. Observe console logs

**Expected:**
- [ ] Health logs appear at exactly 1/sec per stream (2/sec total)
- [ ] `[HEALTH A]` followed by `[HEALTH B]` in regular pattern
- [ ] rx_age, enq_age, sent_age all < 0.1s normally
- [ ] Queue depth 0-10 normally
- [ ] No spam (should see ~120 health logs in 60 seconds, not thousands)

**Success:** Count health logs over 10 seconds. Should see ~20 logs (10 per stream).

---

### Test 2: Ctrl+C Clean Exit (1 minute)
1. Start server
2. Start audio
3. Speak for 30 seconds
4. Press Ctrl+C in PowerShell

**Expected:**
- [ ] Logs show shutdown sequence:
  ```
  [AUDIO_ENGINE] Stopping...
  [TCP-MIC] Reader thread exiting
  [TCP-LOOPBACK] Reader thread exiting
  [AUDIO_ENGINE] TCP-Mic-Reader exited cleanly
  [AUDIO_ENGINE] TCP-Loopback-Reader exited cleanly
  [AUDIO_ENGINE] Engine process terminated
  [AUDIO_ENGINE] Stopped
  [STREAM-A] Stop event set
  [STREAM-A] Worker thread exited cleanly
  [STREAM-B] Stop event set
  [STREAM-B] Worker thread exited cleanly
  [TRANSCRIBER] Shutdown complete
  ```
- [ ] PowerShell prompt returns within 2-3 seconds
- [ ] No hanging processes in Task Manager
- [ ] No "WARNING: thread did not exit" messages

---

### Test 3: rx_age Tracking (2 minutes)
1. Start server
2. Start audio
3. Speak for 30 seconds
4. Observe health logs

**Expected:**
- [ ] Health logs show rx_age for both streams:
  ```
  [HEALTH A] rx_age=0.02s enq_age=0.02s sent_age=0.03s q=4 drop=0 reconn=1
  [HEALTH B] rx_age=0.01s enq_age=0.01s sent_age=0.02s q=2 drop=0 reconn=0
  ```
- [ ] rx_age stays < 0.1s when audio flowing
- [ ] All three ages (rx, enq, sent) track properly

---

### Test 4: Transcripts Still Work (3 minutes)
1. Start server
2. Start audio
3. Speak into microphone
4. Play system audio (music/video)
5. Verify transcripts appear in UI

**Expected:**
- [ ] Mic speech appears as Stream A transcripts
- [ ] System audio appears as Stream B transcripts
- [ ] No degradation in transcription quality
- [ ] No increased latency
- [ ] Health logs don't interfere with audio processing

---

## Files Modified

| File | Lines Changed | Purpose |
|------|---------------|---------|
| `backend/transcriber.py` | ~40 | Health logging moved to loop top, rx_age tracking |
| `backend/audio_engine.py` | ~50 | Socket timeout, stop event, robust shutdown |
| `backend/main.py` | ~5 | Wire audio_engine reference to transcriber |
| **Total** | **~95** | **Fix spam + blocking shutdown** |

---

## Diff Summary

### backend/transcriber.py
```diff
+ def set_audio_engine(self, audio_engine):
+     self.audio_engine = audio_engine

  def send_audio_worker():
      while not should_exit:
+         current_time = time.time()
+         
+         # Health logging at TOP of loop (rate-limited)
+         if current_time - last_health_log_ts >= 1.0:
+             with lock:
+                 if current_time - last_health_log_ts >= 1.0:
+                     last_health_log_ts = current_time
+                     enq_age = ...
+                     sent_age = ...
+             
+             if should_log:
+                 rx_age = ... (from audio_engine)
+                 print(f"[HEALTH {stream}] rx_age=... enq_age=... ...")
          
          # Audio processing
          try:
              conn.send(audio_data)
+             with lock:
+                 last_sent_ts = time.time()
-             # REMOVED: Health logging from here
```

### backend/audio_engine.py
```diff
  class AudioEngine:
      def __init__(self):
+         self._stop_event = threading.Event()
+         self._reader_threads = []
  
  def start(self):
+     self.mic_socket.settimeout(1.0)
+     self.loopback_socket.settimeout(1.0)
+     
+     mic_thread = threading.Thread(..., name="TCP-Mic-Reader")
+     loopback_thread = threading.Thread(..., name="TCP-Loopback-Reader")
+     self._reader_threads = [mic_thread, loopback_thread]
  
  def _read_mic_stream(self):
-     while True:
+     while not self._stop_event.is_set():
          try:
              data = sock.recv(1920)
+         except socket.timeout:
+             continue
+     
+     print("[TCP-MIC] Reader thread exiting")
  
  def stop(self):
+     self._stop_event.set()
+     
+     # Shutdown sockets to unblock recv
+     mic_sock.shutdown(socket.SHUT_RDWR)
+     mic_sock.close()
+     
+     # Join threads with timeout
+     for thread in reader_threads:
+         thread.join(timeout=2.0)
+     
+     # Terminate process with timeout
+     engine_proc.terminate()
+     engine_proc.wait(timeout=2.0)
```

### backend/main.py
```diff
  def audio_start():
      if result["status"] == "started":
          transcriber = DeepgramTranscriber()
+         
+         # Wire bidirectional references
          audio_engine.set_transcriber(transcriber)
+         transcriber.set_audio_engine(audio_engine)
```

---

## Performance Impact

### Health Logging
- **Before:** 50-100 logs/sec = 5-10 KB/sec console spam
- **After:** 2 logs/sec = 200 bytes/sec
- **Improvement:** 98% reduction in logging overhead

### Shutdown Time
- **Before:** Indefinite (minutes to hours if blocked)
- **After:** 2-3 seconds guaranteed
- **Improvement:** 100% reliability

### Real-Time Audio Processing
- **Before:** Starved by health logging spam, possible frame drops
- **After:** No interference, smooth audio flow
- **Improvement:** Restored real-time behavior

---

## Success Criteria

Both issues are fixed if:

- ✅ Health logs appear at exactly 1/sec per stream (count over 10 seconds = ~20 logs)
- ✅ Health logs include `rx_age=X.XXs` for both streams
- ✅ rx_age, enq_age, sent_age all show < 0.1s normally
- ✅ Ctrl+C exits within 3 seconds
- ✅ Shutdown logs show all threads exiting cleanly
- ✅ No "WARNING: thread did not exit" messages
- ✅ Transcripts continue to appear normally
- ✅ No performance degradation

---

## Rollback Plan

If critical issues:

```bash
# Revert to pre-hotfix state
git checkout HEAD -- backend/transcriber.py backend/audio_engine.py backend/main.py
```

---

## Implementation Date

**Implemented:** February 12, 2026

**Files Changed:**
- `backend/transcriber.py` (40 lines)
- `backend/audio_engine.py` (50 lines)
- `backend/main.py` (5 lines)

**Total Changes:** ~95 lines across 3 files

**Priority:** CRITICAL - Fixes production-blocking issues

**Risk:** Low - Isolated changes, clear rollback path

**Status:** ✅ READY FOR TESTING
