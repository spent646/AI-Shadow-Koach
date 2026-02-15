# Testing Commands - Deadlock & Timeout Fix

## Prerequisites

```powershell
# 1. Verify dependencies installed
pip install -r requirements.txt

# 2. Check Deepgram API key in .env
cat .env | Select-String "DEEPGRAM_API_KEY"

# 3. Build audio engine (if not built)
cd engine
cmake -B build -G "Visual Studio 17 2022"
cmake --build build --config Release
cd ..
```

---

## Test 1: Basic Functionality (2 minutes)

```powershell
# Start the server
python -m uvicorn backend.main:app --reload
```

**In browser:** http://localhost:8000

**Steps:**
1. Click "Start Audio"
2. Speak continuously: "Testing stream A, one two three four five..."
3. Play system audio (YouTube, Spotify, etc.)
4. Keep speaking/playing audio for 2 minutes
5. Click "Stop Audio"

**Expected Console Output:**
```
[STREAM-A] Initial connection established successfully
[STREAM-B] Initial connection established successfully
[QUEUE-A] Enqueued 100 audio packets, current queue size: 2
[QUEUE-B] Enqueued 100 audio packets, current queue size: 1
[STREAM-A] Audio flowing: sent 1920 bytes, queue size: 2
[STREAM-B] Audio flowing: sent 1920 bytes, queue size: 1
[TRANSCRIPT][FINAL] Stream A: testing stream a one two three four five
[TRANSCRIPT][FINAL] Stream B: <system audio transcription>
```

**❌ Should NOT see:**
```
1011: did not receive audio data or a text message within the timeout window
PROACTIVE RECONNECT
DEBUG-H5
```

**✅ Success Criteria:**
- Both Stream A and B produce FINAL transcripts
- No 1011 timeout errors
- PowerShell exits cleanly when stopped

---

## Test 2: Silence/Keepalive Test (60 seconds)

```powershell
python -m uvicorn backend.main:app --reload
```

**Steps:**
1. Click "Start Audio"
2. Speak once: "Testing keepalive"
3. Stay silent for 60 seconds (don't speak, no system audio)
4. Speak again: "Keepalive test complete"
5. Click "Stop Audio"

**Expected Console Output:**
```
[STREAM-A] Initial connection established successfully
[STREAM-B] Initial connection established successfully
[TRANSCRIPT][FINAL] Stream A: testing keepalive
[STREAM-A] Keepalive sent (idle for 3.1s)
[STREAM-B] Keepalive sent (idle for 3.0s)
[STREAM-A] Keepalive sent (idle for 3.1s)
[STREAM-B] Keepalive sent (idle for 3.0s)
... (keepalive logs every ~3s during silence)
[TRANSCRIPT][FINAL] Stream A: keepalive test complete
```

**✅ Success Criteria:**
- Keepalive logs appear every ~3 seconds during silence
- No 1011 timeout errors during 60s silence
- Transcription resumes immediately when speaking again

---

## Test 3: Continuous Operation (5+ minutes)

```powershell
python -m uvicorn backend.main:app --reload
```

**Steps:**
1. Click "Start Audio"
2. Speak intermittently for 5 minutes (speak 10s, silent 10s, repeat)
3. Have background system audio playing
4. Monitor console logs
5. Click "Stop Audio"

**Expected Console Output Pattern:**
```
[QUEUE-A] Enqueued 100 audio packets, current queue size: 2
[STREAM-A] Audio flowing: sent 1920 bytes, queue size: 2
[TRANSCRIPT][FINAL] Stream A: ...
[STREAM-A] Keepalive sent (idle for 3.1s)  ← During silence
[QUEUE-A] Enqueued 200 audio packets, current queue size: 1
[STREAM-A] Audio flowing: sent 1920 bytes, queue size: 1
[TRANSCRIPT][FINAL] Stream A: ...
```

**✅ Success Criteria:**
- Both streams remain active for full 5 minutes
- No forced reconnections (no "PROACTIVE RECONNECT" logs)
- Queue size stays small (< 10 typically)
- No 1011 errors

---

## Test 4: Shutdown Behavior

```powershell
python -m uvicorn backend.main:app --reload
```

**Steps:**
1. Click "Start Audio"
2. Wait 5 seconds
3. Click "Stop Audio"
4. Check if PowerShell returns immediately

**Expected Console Output:**
```
[TRANSCRIBER] Shutting down all streams
[STREAM-A] Stopping stream
[STREAM-A] Stream stopped
[STREAM-B] Stopping stream
[STREAM-B] Stream stopped
[TRANSCRIBER] Shutdown complete
```

**Then press Ctrl+C to stop uvicorn:**
```
INFO:     Shutting down
INFO:     Finished server process [xxxx]
```

**✅ Success Criteria:**
- Stop button immediately stops transcription
- Shutdown logs appear in correct order
- Ctrl+C immediately exits uvicorn
- No hanging processes (check Task Manager)
- PowerShell prompt returns (no deadlock)

---

## Test 5: Status Endpoint Check

```powershell
# In another PowerShell window:
curl http://localhost:8000/audio/status | ConvertFrom-Json | ConvertTo-Json
```

**Expected Output:**
```json
{
  "engine": {
    "running": true
  },
  "mic": {
    "tcp_connected": true,
    "bytes_received": 384000  // Should increase
  },
  "loopback": {
    "tcp_connected": true,
    "bytes_received": 384000  // Should increase
  }
}
```

**✅ Success Criteria:**
- `bytes_received` increases when checking multiple times
- Both `tcp_connected` are true
- Engine shows `running: true`

---

## Test 6: Logging Validation

```powershell
# Start server and pipe logs to file
python -m uvicorn backend.main:app --reload 2>&1 | Tee-Object -FilePath test_log.txt
```

**After 2 minutes of operation:**

```powershell
# Check for 1011 errors (should be zero)
Select-String "1011" test_log.txt

# Check for proactive reconnects (should be zero)
Select-String "PROACTIVE RECONNECT" test_log.txt

# Count FINAL transcripts for Stream A
(Select-String "\[TRANSCRIPT\]\[FINAL\] Stream A" test_log.txt).Count

# Count FINAL transcripts for Stream B
(Select-String "\[TRANSCRIPT\]\[FINAL\] Stream B" test_log.txt).Count

# Check keepalive logs
Select-String "Keepalive sent" test_log.txt | Select-Object -First 10
```

**✅ Success Criteria:**
- Zero 1011 errors
- Zero proactive reconnects
- Multiple FINAL transcripts for both streams
- Keepalive logs present during idle periods

---

## Test 7: Queue Health Check

```powershell
python -m uvicorn backend.main:app --reload
```

**Monitor these log lines:**
```
[QUEUE-A] Enqueued 100 audio packets, current queue size: 2
[QUEUE-A] Enqueued 200 audio packets, current queue size: 1
[QUEUE-A] Enqueued 300 audio packets, current queue size: 3
```

**✅ Success Criteria:**
- Queue size stays < 10 during normal operation
- No "Queue full" warnings
- Enqueue count increases steadily (~100 every 2 seconds)

**❌ Warning Signs:**
- Queue size > 50: Consumer thread may be stuck
- Queue size growing: Send rate slower than enqueue rate
- No enqueue logs: Audio capture not working

---

## Quick Smoke Test (30 seconds)

```powershell
# One-liner to start, test, and stop
python -m uvicorn backend.main:app --reload
# 1. Open http://localhost:8000
# 2. Click Start, speak for 30s, click Stop
# 3. Check for [TRANSCRIPT][FINAL] in console
# 4. Ctrl+C to exit
```

**✅ Success if you see:**
```
[STREAM-A] Initial connection established successfully
[TRANSCRIPT][FINAL] Stream A: <your speech>
[TRANSCRIBER] Shutdown complete
```

---

## Troubleshooting Commands

### Check if audio engine is running:
```powershell
Get-Process | Where-Object {$_.Name -like "*audio*"}
```

### Check if ports are listening:
```powershell
netstat -ano | findstr "17711"
netstat -ano | findstr "17712"
```

### Kill stuck processes:
```powershell
# Kill Python
Get-Process python | Stop-Process -Force

# Kill audio engine
Get-Process | Where-Object {$_.Name -like "*audio*"} | Stop-Process -Force
```

### Clean restart:
```powershell
# Kill all related processes
Get-Process python | Stop-Process -Force
Get-Process | Where-Object {$_.Name -like "*audio*"} | Stop-Process -Force

# Wait 2 seconds
Start-Sleep -Seconds 2

# Start fresh
python -m uvicorn backend.main:app --reload
```

### Check for lingering threads:
```python
# Add this temporarily to backend/main.py for debugging:
import threading
print(f"Active threads: {threading.active_count()}")
print(f"Thread list: {[t.name for t in threading.enumerate()]}")
```

---

## Performance Benchmarks

### Normal Operation:
- **Queue size:** 1-5 packets
- **Keepalive interval:** ~3 seconds during silence
- **Audio packets:** ~50/second (one 20ms frame per 0.02s)
- **Enqueue rate:** ~100 packets every 2 seconds
- **Latency:** < 500ms from speech to transcript

### Expected Log Frequency:
- **Queue logs:** Every 100 packets (~2 seconds)
- **Audio flowing logs:** Every 50 iterations (~5 seconds when active)
- **Keepalive logs:** Every 30 iterations (~3 seconds when idle)
- **FINAL transcripts:** 1-5 per second when speaking continuously

---

## Success Checklist

After running all tests, verify:

- [ ] Both Stream A and B produce FINAL transcripts
- [ ] No 1011 timeout errors in logs
- [ ] No "PROACTIVE RECONNECT" messages
- [ ] Keepalive sent during silence periods
- [ ] Queue size stays < 10
- [ ] PowerShell exits cleanly (no hang)
- [ ] Ctrl+C stops server immediately
- [ ] No stuck processes in Task Manager
- [ ] `bytes_received` increases in status endpoint
- [ ] Transcription resumes after silence

**If all boxes checked:** ✅ Fix is successful!

---

## Regression Test (Optional)

To verify the fix, you can temporarily revert to old code:

```powershell
# Backup fixed version
Copy-Item backend\transcriber.py backend\transcriber_fixed.py

# Revert to old version (if available in git)
git checkout HEAD~1 -- backend\transcriber.py

# Run Test 1 - should see 1011 errors and proactive reconnects
python -m uvicorn backend.main:app --reload

# Restore fixed version
Copy-Item backend\transcriber_fixed.py backend\transcriber.py -Force
```

This proves the fix actually resolves the issue.
