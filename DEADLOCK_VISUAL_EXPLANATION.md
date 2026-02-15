# Deadlock Analysis - Visual Explanation

## BEFORE FIX: Deadlock Scenario

```
THREAD 1 (Deepgram callback)                    THREAD 2 (Worker heartbeat)
================================                ================================
on_message() called                             
  |                                             
  v                                             
ACQUIRE stream_state.lock ◄─────────────────────── WAITING for stream_state.lock
  |                                                 (blocked, can't proceed)
  | (holding lock)                                  
  v                                                 
Check active state                                  
  |                                                 
  v                                                 
Call callback(sentence, is_final)                   
  |                                                 
  | (STILL holding stream_state.lock!)              
  v                                                 
on_transcript_event() in main.py                    
  |                                                 
  v                                                 
signals_analyzer.add_final_transcript()             
  |                                                 
  v                                                 
ACQUIRE analysis_lock                               
  |                                                 
  v                                                 
Call should_analyze()                               
  |                                                 
  v                                                 
Try ACQUIRE analysis_lock AGAIN                     
  |                                                 
  X DEADLOCK!                                       X DEADLOCK!
  (Lock not re-entrant)                             (Waiting forever)
```

**Result:** System freezes, transcripts stop, app hangs.

---

## AFTER FIX: No Deadlock

```
THREAD 1 (Deepgram callback)                    THREAD 2 (Worker heartbeat)
================================                ================================
on_message() called                             
  |                                             
  v                                             
ACQUIRE stream_state.lock                           
  |                                                 
  v                                                 
Check active state                                  
  |                                                 
  v                                                 
Copy callback reference                             
  |                                                 
  v                                                 
Update counters                                     
  |                                                 
  v                                                 
RELEASE stream_state.lock ──────────────────────► ACQUIRE stream_state.lock
                                                    |
                                                    v
Call callback(sentence, is_final)                  Read counters
  |                                                 |
  | (no lock held)                                  v
  v                                                 RELEASE stream_state.lock
on_transcript_event() in main.py                    
  |                                                 
  v                                                 
signals_analyzer.add_final_transcript()             
  |                                                 
  v                                                 
ACQUIRE analysis_lock                               
  |                                                 
  v                                                 
Call _should_analyze_locked()                       
  |                                                 
  | (lock already held, use internal version)       
  v                                                 
Check conditions (no lock acquisition)              
  |                                                 
  v                                                 
RELEASE analysis_lock                               
  |                                                 
  v                                                 
Return to Deepgram                                  
```

**Result:** System runs smoothly, no deadlocks, transcripts flow continuously.

---

## Key Differences

### Problem 1: Lock-Held-While-Calling-Callback

**Before:**
```python
with lock:
    callback()  # ❌ Callback can acquire other locks → deadlock
```

**After:**
```python
with lock:
    callback_ref = callback
# Lock released
callback_ref()  # ✓ No lock held during callback
```

### Problem 2: Re-entrant Lock Acquisition

**Before:**
```python
def add_transcript():
    with lock:
        should_analyze()  # ❌ Tries to acquire lock again

def should_analyze():
    with lock:  # ❌ Lock already held by caller
        ...
```

**After:**
```python
def add_transcript():
    with lock:
        _should_analyze_locked()  # ✓ Internal version, no lock

def should_analyze():
    with lock:
        return _should_analyze_locked()  # ✓ Public API acquires lock

def _should_analyze_locked():
    # ✓ Assumes lock held, does work
    ...
```

---

## Lock Ordering Principle

**Rule:** Never hold Lock A while trying to acquire Lock B if another thread might hold Lock B while trying to acquire Lock A.

**Before Fix (VIOLATED):**
- Thread 1: `stream_state.lock` → `analysis_lock`
- Thread 2: `analysis_lock` → `stream_state.lock` (potential)
- Result: Deadlock possible

**After Fix (SATISFIED):**
- Thread 1: `stream_state.lock` (short hold) → release → `analysis_lock`
- Thread 2: `stream_state.lock` (independent)
- Thread 3: `analysis_lock` (independent)
- Result: No lock overlap, no deadlock

---

## Real-World Symptoms

### Before Fix
```
[MIC] Stats: rx_bytes/sec=10240, tx_bytes/sec=10240  ← Still running
[LOOPBACK] Stats: rx_bytes/sec=8192, tx_bytes/sec=8192  ← Still running

UI shows:
- "Hello how are..." ← Stopped after 3 words
- Bytes received: 2048 (frozen)
- No new transcripts

Faulthandler:
Thread 1: File "transcriber.py", line 246, in on_message
  with captured_stream_state.lock:
Thread 2: File "transcriber.py", line 341, in send_audio_worker
  with captured_stream_state.lock:
```

### After Fix
```
[HEALTH A] rx_age=0.12s enq_age=0.03s sent_age=0.05s transcript_age=0.28s q=3 drop=0
[HEALTH B] rx_age=0.15s enq_age=0.04s sent_age=0.06s transcript_age=0.31s q=2 drop=0

UI shows:
- "Hello how are you doing today? I am working on..."
- Bytes received: 204800 (continuously updating)
- Transcripts flowing in real-time

No faulthandler dumps (no deadlock)
```
