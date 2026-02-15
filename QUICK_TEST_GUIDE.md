# Quick Test Guide - Production Bug Fix

**Goal**: Verify the production bug fix works correctly in < 5 minutes.

---

## Prerequisites

- Python 3.10+
- All dependencies installed (`pip install -r requirements.txt`)
- Audio engine built (`engine/build/Release/audio_engine.exe`)
- `.env` file with valid API keys

---

## Step 1: Run Validation Test (30 seconds)

```bash
python test_bug_fix.py
```

**Expected Output**:
```
============================================================
PRODUCTION BUG FIX - VALIDATION TEST SUITE
============================================================

✓ TEST 1 PASSED: All imports successful
✓ TEST 2 PASSED: Queue exception handling correct
✓ TEST 3 PASSED: Audio diagnostics working
✓ TEST 4 PASSED: SSE keepalive implemented correctly
✓ TEST 5 PASSED: RMS diagnostics integrated
✓ TEST 6 PASSED: Deepgram config logging implemented

============================================================
TEST SUMMARY
============================================================
  Total tests: 6
  Passed: 6
  Failed: 0

✓✓✓ ALL TESTS PASSED ✓✓✓
============================================================
```

**If failed**: Check error messages and fix issues before proceeding.

---

## Step 2: Start Backend (10 seconds)

```bash
python -m backend.main
```

**Expected Output** (should see these logs):
```
============================================================
AI SHADOW COACH - STARTUP
============================================================

============================================================
CONFIGURATION
============================================================
LLM Provider:            gemini
Gemini API Key:          ****
Deepgram API Key:        ****
Engine Executable:       engine/build/Release/audio_engine.exe
...
============================================================

INFO:     Started server process
INFO:     Uvicorn running on http://0.0.0.0:8000
```

**Leave this running in terminal.**

---

## Step 3: Test SSE Stream (30 seconds)

Open new terminal:

```bash
curl -N http://localhost:8000/transcript/stream
```

**Expected Output** (every 10 seconds):
```
: keepalive

: keepalive

: keepalive
```

**Press Ctrl+C to stop.**

**Original terminal should show**:
```
[SSE] Client disconnected (cancelled)
[SSE] Event generator exiting
```

**✓ No exceptions, clean disconnect!**

---

## Step 4: Test Audio Capture (2 minutes)

### 4a. Open UI
Navigate to: http://localhost:8000

### 4b. Start Audio
Click "Start Audio" button.

**Backend logs should show**:
```
[AUDIO_ENGINE] Engine process started
[STREAM-A][W-********] Deepgram config:
  model=nova-2
  encoding=linear16
  sample_rate=48000
  channels=1
[STREAM-B][W-********] Deepgram config:
  model=nova-2
  encoding=linear16
  sample_rate=48000
  channels=1
[TCP-MIC] Reader thread started
[TCP-LOOPBACK] Reader thread started
```

### 4c. Test Microphone (Stream A)
Speak into microphone:
```
"Hello, this is a test."
```

**Expected Logs** (within 5 seconds):
```
[AUDIO-DIAG A] RMS=2341.2 peak=[-8234,7821] samples=960 silent=False
[TRANSCRIPT][INTERIM] Stream A: Hello
[TRANSCRIPT][FINAL] Stream A: Hello, this is a test.
```

**UI should show transcript in panel A.**

### 4d. Test Loopback (Stream B)
Play YouTube video with speech (e.g., https://www.youtube.com/watch?v=dQw4w9WgXcQ)

**Expected Logs** (within 10 seconds):
```
[AUDIO-DIAG B] RMS=1823.5 peak=[-5821,6234] samples=960 silent=False
[TRANSCRIPT][INTERIM] Stream B: Never gonna
[TRANSCRIPT][FINAL] Stream B: Never gonna give you up
```

**UI should show transcript in panel B.**

---

## Step 5: Verify Health Endpoint (10 seconds)

```bash
curl http://localhost:8000/health | jq
```

**Expected Output**:
```json
{
  "status": "healthy",
  "audio_engine": {
    "engine": {
      "running": true
    },
    "mic": {
      "tcp_connected": true,
      "bytes_received": 1234567
    },
    "loopback": {
      "tcp_connected": true,
      "bytes_received": 987654
    }
  },
  "transcriber": {
    "streams": {
      "A": {
        "active": true,
        "transcript_age_sec": 2.15,
        "audio_sent": 247,
        "transcripts_received": 12
      },
      "B": {
        "active": true,
        "transcript_age_sec": 3.42,
        "audio_sent": 247,
        "transcripts_received": 8
      }
    }
  }
}
```

**Key Metrics** (healthy):
- `status`: "healthy"
- `tcp_connected`: true (both streams)
- `bytes_received`: increasing
- `transcript_age_sec`: < 10 seconds (if audio active)
- `transcripts_received`: > 0 (if audio active)

---

## Step 6: Run Soak Test (5 minutes - OPTIONAL)

```bash
python backend/soak_live.py --minutes 5
```

**Expected Output** (every 5 seconds):
```
[SOAK-TEST] Check #1 (elapsed: 0.1m, remaining: 4.9m)
[SOAK-TEST] ✓ Health check PASSED

[SOAK-TEST] Check #60 (elapsed: 5.0m, remaining: 0.0m)
[SOAK-TEST] ✓ Health check PASSED

============================================================
[SOAK-TEST] ✓✓✓ SOAK TEST PASSED ✓✓✓
============================================================
```

**Exit code**: 0 (success)

---

## Troubleshooting

### Issue: Test script fails with encoding error
**Solution**:
```bash
# Windows PowerShell
$env:PYTHONIOENCODING = "utf-8"
python test_bug_fix.py
```

### Issue: "Engine executable not found"
**Solution**:
```bash
# Build engine first
cd engine
mkdir build
cd build
cmake .. -G "Visual Studio 17 2022"
cmake --build . --config Release
cd ../..
```

### Issue: No transcripts appear
**Check logs for**:
```
[AUDIO-DIAG A] RMS=0.8 ... silent=True
```
**Solution**: Audio is silent, speak louder or check microphone selection.

**Check logs for**:
```
[HEALTH A] transcript_age=45.2s
```
**Solution**: Deepgram not responding, check API key or network.

### Issue: SSE stream still crashes
**Check logs for**:
```
[ERROR] transcript stream error: ... Queue has no attribute Empty
```
**Solution**: Changes not applied, verify files are saved and backend restarted.

### Issue: Loopback RMS is 0 when YouTube plays
**Solution**: Wrong capture device selected, check Windows sound settings (loopback should capture default render device).

---

## Success Checklist

After completing all steps, you should have:

- [x] All 6 validation tests passing
- [x] Backend starts without errors
- [x] SSE keepalive messages every 10 seconds
- [x] Deepgram config logged at startup
- [x] RMS diagnostics logged every 5 seconds
- [x] Mic transcripts appear when speaking
- [x] Loopback transcripts appear with YouTube
- [x] Health endpoint shows "healthy"
- [x] No `Queue.Empty` exceptions in logs
- [x] Clean SSE disconnect (no crashes)
- [x] (Optional) 5-minute soak test passed

---

## Quick Reference

### Key Log Patterns (Healthy)
```
✓ [AUDIO-DIAG A] RMS=2341.2 ... silent=False
✓ [AUDIO-DIAG B] RMS=1823.5 ... silent=False
✓ [TRANSCRIPT][FINAL] Stream A: ...
✓ [TRANSCRIPT][FINAL] Stream B: ...
✓ [HEALTH A] transcript_age=2.15s
✓ [SSE] Event generator exiting (clean)
```

### Red Flags (Issues)
```
❌ [ERROR] transcript stream error: Queue has no attribute Empty
❌ [AUDIO-DIAG B] RMS=0.8 ... silent=True (YouTube playing)
❌ [HEALTH B] transcript_age=45.2s (RMS > 1000)
❌ AttributeError / UnicodeError / WinError 10054
```

---

## Time Breakdown

- Step 1 (Validation): 30 seconds
- Step 2 (Start Backend): 10 seconds
- Step 3 (SSE Test): 30 seconds
- Step 4 (Audio Test): 2 minutes
- Step 5 (Health Check): 10 seconds
- Step 6 (Soak Test): 5 minutes (optional)

**Total**: ~4 minutes (required), ~9 minutes (with soak test)

---

## Next Steps

After successful testing:
1. Deploy to production
2. Monitor logs for 30 minutes
3. Run extended soak test (30+ minutes)
4. Update documentation if needed

---

**Questions?** Check `PRODUCTION_BUG_FIX.md` for detailed documentation.

**Issues?** Check `BEFORE_AFTER.md` for debugging examples.

---

*Last Updated: 2026-02-14*
