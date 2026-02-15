# Deadlock Fix - Complete Test Plan

## Overview
This test plan verifies that the deadlock fix is correct and production-ready.

---

## Test 1: Automated Stress Test ⭐ RECOMMENDED

**Purpose:** Verify no deadlock under high-load conditions

**Duration:** 3 minutes

**Command:**
```powershell
python test_deadlock_stress.py 180
```

**Expected Output:**
```
[STRESS] elapsed=5.0s transcripts=250 analyzer_calls=80 transcript_age=0.02s errors=0
[STRESS] elapsed=10.0s transcripts=500 analyzer_calls=160 transcript_age=0.01s errors=0
...
[STRESS] elapsed=180.0s transcripts=8847 analyzer_calls=2949 transcript_age=0.02s errors=0
PASS: No deadlock detected, transcripts flowing normally
```

**Success Criteria:**
- ✓ Exit code 0
- ✓ Final transcript_age < 5 seconds
- ✓ errors=0
- ✓ transcripts > 8000 (for 180s test)
- ✓ "PASS" message at end

**Failure Indicators:**
- ❌ transcript_age > 10 seconds
- ❌ errors > 0
- ❌ "FAIL" message
- ❌ Process hangs (no output for 30+ seconds)

---

## Test 2: Manual Production Test

**Purpose:** Verify fix works in real production environment with actual Deepgram API

**Duration:** 5 minutes

**Prerequisites:**
- Valid Deepgram API key in `.env`
- Working microphone
- Chrome/Edge browser

**Steps:**
1. Start the backend:
   ```powershell
   python -m backend.main
   ```

2. Open browser to `http://localhost:8000`

3. Click "Start Audio" button

4. **Speak continuously for 5 minutes**
   - Read from a book/article
   - No long pauses (keep talking)
   - Use both mic and loopback if possible

5. Monitor terminal output

6. Monitor browser UI

**Success Criteria:**
- ✓ Transcripts appear in UI continuously
- ✓ "Bytes received" counters increment smoothly
- ✓ Terminal shows `[HEALTH]` logs every 5 seconds:
  ```
  [HEALTH A] rx_age=0.12s transcript_age=0.28s q=3 drop=0
  [HEALTH B] rx_age=0.15s transcript_age=0.31s q=2 drop=0
  ```
- ✓ transcript_age stays < 5 seconds
- ✓ No gaps in transcript flow
- ✓ Can stop/start audio multiple times

**Failure Indicators:**
- ❌ Transcripts stop appearing after 30-60 seconds
- ❌ "Bytes received" counter freezes
- ❌ No `[FINAL]` logs after initial transcripts
- ❌ transcript_age grows > 10 seconds
- ❌ UI becomes unresponsive
- ❌ Must restart app to recover

---

## Test 3: Stop/Start Cycle Test

**Purpose:** Verify clean shutdown and restart (no zombie threads or stale locks)

**Duration:** 2 minutes

**Steps:**
1. Start the app: `python -m backend.main`
2. Open browser to `http://localhost:8000`
3. Click "Start Audio"
4. Speak for 30 seconds
5. Click "Stop Audio"
6. Wait 5 seconds
7. Click "Start Audio" again
8. Speak for 30 seconds
9. Repeat steps 5-8 five times total

**Success Criteria:**
- ✓ Each start/stop cycle completes without errors
- ✓ Transcripts work correctly after each restart
- ✓ No "Worker thread did not exit" warnings
- ✓ No memory leaks (RSS stays stable)
- ✓ Terminal shows clean shutdown messages:
  ```
  [STREAM-A] Marking stream inactive
  [STREAM-A] Worker thread exited cleanly
  ```

**Failure Indicators:**
- ❌ "Worker thread did not exit within timeout"
- ❌ Errors on subsequent starts
- ❌ Transcripts don't work after restart
- ❌ Memory usage grows with each cycle

---

## Test 4: Lock-Free Callback Verification

**Purpose:** Verify callbacks are invoked outside locks (core fix)

**Method:** Code inspection + logging

**Steps:**
1. Read `backend/transcriber.py` lines 236-258
2. Verify structure matches:
   ```python
   with lock:
       callback_ref = callback
       # counters update
   # Lock released here
   callback_ref(...)  # Must be OUTSIDE with block
   ```

3. Enable debug logging in `on_message()`:
   ```python
   print(f"[DEBUG] Lock held: {captured_stream_state.lock.locked()}")
   callback_ref(sentence, is_final)
   print(f"[DEBUG] Lock held during callback: {captured_stream_state.lock.locked()}")
   ```

4. Run app and check logs

**Success Criteria:**
- ✓ Code structure matches pattern above
- ✓ Callback invoked AFTER `with lock:` block ends
- ✓ Debug logs show lock NOT held during callback

---

## Test 5: Re-entrant Lock Prevention

**Purpose:** Verify no re-entrant lock acquisition (core fix)

**Method:** Code inspection

**Steps:**
1. Read `backend/signals_analyzer.py` lines 40-91
2. Verify pattern:
   ```python
   def add_final_transcript():
       with lock:
           _should_analyze_locked()  # Internal, no lock
   
   def should_analyze():
       with lock:
           return _should_analyze_locked()
   
   def _should_analyze_locked():
       # No lock acquisition here
   ```

**Success Criteria:**
- ✓ `add_final_transcript()` calls `_should_analyze_locked()`
- ✓ `should_analyze()` is public API that acquires lock
- ✓ `_should_analyze_locked()` has NO lock acquisition

---

## Test 6: Faulthandler Thread Dump (Before Fix Only)

**Purpose:** Confirm deadlock exists in unfixed version (for documentation)

**⚠️ WARNING:** Only run this on the UNFIXED version to document the bug.

**Steps:**
1. Revert to buggy code (see REPRODUCTION_GUIDE.md)
2. Enable faulthandler: Already enabled in `transcriber.py:92-100`
3. Start app: `python -m backend.main`
4. Open browser, start audio, speak for 60 seconds
5. Wait for deadlock (transcripts stop)
6. Check terminal for faulthandler dump after 30s

**Expected Output (Deadlock Present):**
```
Thread 1 (0x1234):
  File "backend/transcriber.py", line 244, in on_message
    with captured_stream_state.lock:

Thread 2 (0x5678):
  File "backend/transcriber.py", line 341, in send_audio_worker
    with captured_stream_state.lock:
```

**After Fix:** Should NOT see thread dumps (no deadlock to report)

---

## Test 7: Performance Baseline

**Purpose:** Verify fix has no performance overhead

**Method:** Compare metrics before/after

**Metrics to Measure:**
- Transcripts/second processed
- Memory usage (RSS)
- CPU usage
- Queue sizes
- Dropped packets

**Success Criteria:**
- ✓ Transcripts/sec: No degradation (should be ~50/sec)
- ✓ Memory: No increase (should stay ~100-200MB)
- ✓ CPU: No increase (should stay ~5-15%)
- ✓ Queue sizes: Healthy (< 50 packets)
- ✓ Drops: Minimal (< 1% of total)

**Measurement Command:**
```powershell
# Run stress test with increased duration
python test_deadlock_stress.py 300
```

---

## Test 8: Multi-Stream Concurrency

**Purpose:** Verify fix works with both streams (A and B) active

**Duration:** 3 minutes

**Steps:**
1. Start app with both mic and loopback enabled
2. Speak into mic while playing audio (music/video)
3. Monitor both streams in UI
4. Check health logs show both streams:
   ```
   [HEALTH A] ...
   [HEALTH B] ...
   ```

**Success Criteria:**
- ✓ Both streams show transcripts
- ✓ No deadlock on either stream
- ✓ Health logs for both streams healthy
- ✓ No cross-stream interference

---

## Acceptance Criteria Summary

**All tests must pass:**

| Test | Status | Blocker? |
|------|--------|----------|
| 1. Automated Stress Test | ☐ PASS | YES |
| 2. Manual Production Test | ☐ PASS | YES |
| 3. Stop/Start Cycle | ☐ PASS | YES |
| 4. Lock-Free Callback | ☐ PASS | YES |
| 5. Re-entrant Prevention | ☐ PASS | YES |
| 6. Faulthandler (unfixed) | ☐ N/A | NO |
| 7. Performance Baseline | ☐ PASS | NO |
| 8. Multi-Stream Concurrency | ☐ PASS | NO |

**Minimum for production:**
- Tests 1, 2, 3, 4, 5 must PASS
- Zero deadlocks in 5-minute production test
- Clean stop/start cycles

---

## Quick Verification Checklist

**Run this before deploying to production:**

```powershell
# 1. Quick stress test (1 minute)
python test_deadlock_stress.py 60
# Expected: PASS, transcripts=~3000, errors=0

# 2. Code inspection
# Verify on_message() releases lock before callback
# Verify should_analyze() has internal locked version

# 3. Manual smoke test (2 minutes)
python -m backend.main
# Open browser, start audio, speak for 2 minutes
# Expected: Continuous transcripts, no freezes

# If all pass → READY FOR PRODUCTION ✓
```

---

## Known Limitations

1. **Unicode output on Windows:** Stress test may show encoding error in final summary (cosmetic only, test still passes)

2. **Faulthandler overhead:** 30-second thread dumps add minor logging overhead (can disable in production)

3. **Stress test mock LLM:** Uses simplified mock provider, not real Gemini (real app uses actual Gemini)

---

## Rollback Plan

If deadlock reappears in production:

1. **Immediate:** Revert to last known good version
2. **Check:** Run Test 6 (faulthandler) to capture thread dump
3. **Analyze:** Review thread dump for lock ordering
4. **Fix:** Apply additional lock refactoring if needed
5. **Test:** Re-run full test plan

---

## Sign-off

**Tested by:** _________________

**Date:** _________________

**Test Results:**
- [ ] All blocker tests PASS
- [ ] No deadlocks observed in 5-minute production test
- [ ] Performance metrics acceptable
- [ ] Ready for production deployment

**Notes:**
_______________________________________________________
_______________________________________________________
