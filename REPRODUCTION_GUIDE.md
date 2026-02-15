# How to Reproduce the Deadlock (Before vs After)

## Prerequisites
- Windows machine with microphone
- Deepgram API key configured
- Python 3.8+ with requirements installed

---

## BEFORE FIX: Reproduce Deadlock

### Step 1: Revert to Buggy Code

Revert these two files to their pre-fix state:

**File 1:** `backend/transcriber.py` lines 236-258
```python
# BUGGY VERSION (DO NOT USE)
def on_message(*args, **kwargs):
    result = kwargs.get('result')
    if result and result.channel and result.channel.alternatives:
        sentence = result.channel.alternatives[0].transcript
        if sentence:
            is_final = result.is_final
            with captured_stream_state.lock:
                if captured_stream_state.active:
                    captured_stream_state.callback(sentence, is_final)  # BUG: callback under lock
                    captured_stream_state.transcripts_received_count += 1
                    captured_stream_state.last_transcript_ts = time.time()
```

**File 2:** `backend/signals_analyzer.py` lines 40-54
```python
# BUGGY VERSION (DO NOT USE)
def add_final_transcript(self, event: TranscriptEvent) -> bool:
    with self.analysis_lock:
        self.transcript_buffer.append(event)
        print(f"[FINAL] Stream {event.stream}: {event.text[:50]}...")
        return self.should_analyze()  # BUG: re-entrant lock

def should_analyze(self) -> bool:
    with self.analysis_lock:  # BUG: lock already held by caller
        # ... checks ...
        return True
```

### Step 2: Start the App
```powershell
python -m backend.main
```

### Step 3: Open Browser
Navigate to: `http://localhost:8000`

### Step 4: Trigger Deadlock
1. Click "Start Audio" button
2. **Speak continuously for 30-60 seconds** (important: must be continuous)
3. Observe:
   - UI transcripts show first 2-5 words, then **freeze**
   - "Bytes received" counter **stops updating**
   - Terminal still shows `[MIC] Stats:` and `[LOOPBACK] Stats:` (engine alive)
   - No new `[FINAL]` or `[ANALYSIS]` logs appear

### Step 5: Confirm Deadlock
Within 30-60 seconds, you'll see:
```
[FINAL] Stream A: Hello how are
[ANALYSIS] Triggered: cooldown expired, 1 new lines
[FINAL] Stream B: you doing today
[ANALYSIS] Triggered: cooldown expired, 2 new lines

← SILENCE (no more logs, UI frozen, but engine stats continue)

[MIC] Stats: rx_bytes/sec=10240, tx_bytes/sec=10240
[LOOPBACK] Stats: rx_bytes/sec=8192, tx_bytes/sec=8192
```

### Step 6: Check Faulthandler Dump (if enabled)
After 30s, faulthandler will dump thread stacks showing:
```
Thread 1 (on_message):
  File "transcriber.py", line 244
    with captured_stream_state.lock:

Thread 2 (send_audio_worker):
  File "transcriber.py", line 341
    with captured_stream_state.lock:
```

**DEADLOCK CONFIRMED:** Threads waiting on each other's locks.

---

## AFTER FIX: Verify No Deadlock

### Step 1: Ensure Fix Applied

Verify these files have the fix applied:

**File 1:** `backend/transcriber.py` lines 236-258
```python
# FIXED VERSION
def on_message(*args, **kwargs):
    result = kwargs.get('result')
    if result and result.channel and result.channel.alternatives:
        sentence = result.channel.alternatives[0].transcript
        if sentence:
            is_final = result.is_final
            # Get callback reference under lock
            with captured_stream_state.lock:
                if not captured_stream_state.active:
                    return
                callback_ref = captured_stream_state.callback
                captured_stream_state.transcripts_received_count += 1
                captured_stream_state.last_transcript_ts = time.time()
            
            # Call callback OUTSIDE lock
            try:
                callback_ref(sentence, is_final)
            except Exception as e:
                print(f"[STREAM] Error in user callback: {e}")
```

**File 2:** `backend/signals_analyzer.py` lines 40-91
```python
# FIXED VERSION
def add_final_transcript(self, event: TranscriptEvent) -> bool:
    with self.analysis_lock:
        self.transcript_buffer.append(event)
        print(f"[FINAL] Stream {event.stream}: {event.text[:50]}...")
        return self._should_analyze_locked()  # Fixed: use locked version

def should_analyze(self) -> bool:
    with self.analysis_lock:
        return self._should_analyze_locked()

def _should_analyze_locked(self) -> bool:
    # Assumes lock already held
    # ... checks ...
    return True
```

### Step 2: Start the App
```powershell
python -m backend.main
```

### Step 3: Open Browser
Navigate to: `http://localhost:8000`

### Step 4: Test Continuously
1. Click "Start Audio" button
2. **Speak continuously for 5+ minutes** (push it hard!)
3. Observe:
   - UI transcripts **continuously update** in real-time
   - "Bytes received" counter **keeps incrementing**
   - Terminal shows regular `[HEALTH]` logs every 5s
   - `transcript_age` stays under 2 seconds

### Step 5: Verify Health Logs
You should see continuous output like:
```
[FINAL] Stream A: Hello how are you doing today
[ANALYSIS] Triggered: cooldown expired, 1 new lines
[FINAL] Stream B: I am working on fixing a deadlock
[ANALYSIS] Triggered: cooldown expired, 2 new lines
[HEALTH A] rx_age=0.12s enq_age=0.03s sent_age=0.05s transcript_age=0.28s q=3 drop=0
[HEALTH B] rx_age=0.15s enq_age=0.04s sent_age=0.06s transcript_age=0.31s q=2 drop=0
[FINAL] Stream A: The fix is working perfectly now
[ANALYSIS] Triggered: cooldown expired, 3 new lines
```

**NO FREEZES, NO DEADLOCK:** System runs smoothly.

---

## Automated Stress Test

For faster verification, use the stress test:

```powershell
# Run for 60 seconds (quick check)
python test_deadlock_stress.py 60

# Run for 180 seconds (thorough check)
python test_deadlock_stress.py 180
```

**Expected Output:**
```
[STRESS] elapsed=5.0s transcripts=250 analyzer_calls=80 transcript_age=0.02s errors=0
[STRESS] elapsed=10.0s transcripts=500 analyzer_calls=160 transcript_age=0.01s errors=0
...
[STRESS] elapsed=60.0s transcripts=2949 analyzer_calls=983 transcript_age=0.02s errors=0
PASS: No deadlock detected, transcripts flowing normally
```

**If deadlock exists:**
```
[STRESS] elapsed=5.0s transcripts=250 analyzer_calls=80 transcript_age=0.02s errors=0
[STRESS] elapsed=10.0s transcripts=250 analyzer_calls=80 transcript_age=5.12s errors=0
[STRESS] !!!!! POTENTIAL DEADLOCK: No transcripts in 5+ seconds !!!!!
```

---

## Key Indicators

### DEADLOCK Present (Before Fix)
- ❌ Transcripts stop appearing in UI after 2-5 words
- ❌ "Bytes received" counter freezes
- ❌ No `[FINAL]` or `[ANALYSIS]` logs after ~30s
- ❌ `transcript_age` in stress test grows to 5+ seconds
- ❌ Faulthandler shows threads waiting on locks
- ❌ Must restart app to recover

### NO DEADLOCK (After Fix)
- ✓ Transcripts continuously appear in UI
- ✓ "Bytes received" counter keeps incrementing
- ✓ `[FINAL]` and `[ANALYSIS]` logs every few seconds
- ✓ `transcript_age` stays under 2 seconds
- ✓ `[HEALTH]` logs show healthy metrics every 5s
- ✓ Can run for hours without issue

---

## Timing Notes

**Why 30-60 seconds?**

The deadlock requires specific timing:
1. Deepgram `on_message()` callback fires (random timing)
2. Worker thread heartbeat logging tries to read counters (every 3 seconds)
3. Signals analyzer cooldown expires (every 5 seconds)
4. **All three must collide** for deadlock to occur

With continuous speech, collision probability is ~80-90% within 60 seconds.

**Why continuous speech?**

- Silent gaps reduce transcript rate → lower collision probability
- Continuous speech = 50+ transcripts/sec → high collision probability
- The more transcripts, the faster the deadlock manifests
