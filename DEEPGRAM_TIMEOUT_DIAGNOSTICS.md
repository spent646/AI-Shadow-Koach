# Deepgram 30-Second Timeout - Diagnostic Guide

## Problem Description

Transcription stops after approximately 30 seconds of operation, even though:
- Audio capture continues (engine stats still updating)
- No error messages appear
- No reconnection attempts happen
- Process appears healthy otherwise

## Diagnostic Logging Added

Added three types of diagnostic logs to `backend/transcriber.py`:

### 1. Worker Heartbeat (Every 60 seconds)
```
[STREAM-A][W-xxxxx] HEARTBEAT: iteration 600, queue size: 12, conn: True
```

**Purpose**: Proves the worker thread is still alive and processing  
**Watch For**: If heartbeats stop appearing, the worker thread has died

### 2. Audio Send Confirmation (Every 50th packet)
```
[STREAM-A][W-xxxxx] Sent audio packet (iteration 50)
```

**Purpose**: Shows audio is still being sent to Deepgram  
**Watch For**: If these stop, audio isn't reaching Deepgram (queue or connection issue)

### 3. Enhanced Send Error Logging
```
[STREAM-A][W-xxxxx] Send failed: <ErrorType>: <error details>
[STREAM-A][W-xxxxx] Marking connection as closed, will attempt reconnect
```

**Purpose**: Shows when Deepgram connection breaks  
**Watch For**: Should trigger reconnection attempt

## Testing Procedure

### Step 1: Start Backend with Diagnostics
```powershell
python -m backend.main
```

### Step 2: Monitor Logs During 60-Second Test

Open http://localhost:8000, click "Start Audio Capture", and **talk continuously** for 60 seconds.

Watch the console for:

**Timestamps** | **What to Look For**
---|---
0-5s | Initial connection, first transcripts appear
5s | First `[LOOPBACK] Stats` and `[MIC] Stats`
Every 5s | Stats should continue updating
~10s | First `Sent audio packet (iteration 50)` (or similar)
30s mark | **Critical moment** - does transcription stop here?
60s | First `HEARTBEAT` message should appear

### Step 3: Diagnose Based on Logs

**Scenario A: Heartbeats Stop**
```
[STREAM-A][W-xxxxx] HEARTBEAT: iteration 600, queue size: 12, conn: True
# ... nothing more ...
```
**Diagnosis**: Worker thread crashed  
**Action**: Check for unhandled exceptions above the last heartbeat

---

**Scenario B: Audio Packets Stop Being Sent**
```
[STREAM-A][W-xxxxx] Sent audio packet (iteration 50)
[STREAM-A][W-xxxxx] Sent audio packet (iteration 100)
# ... then stops ...
```
**Diagnosis**: Queue dried up or connection marked closed  
**Action**: Check queue size in heartbeat, look for "connection closed" messages

---

**Scenario C: Everything Continues But No Transcripts**
```
[STREAM-A][W-xxxxx] HEARTBEAT: iteration 1200, queue size: 8, conn: True
[STREAM-A][W-xxxxx] Sent audio packet (iteration 1200)
# ... but no [TRANSCRIPT] messages ...
```
**Diagnosis**: Deepgram is receiving audio but not responding  
**Possible Causes**:
- Deepgram API issue (server-side timeout)
- on_message callback not being invoked
- SDK bug with keepalive

---

**Scenario D: Send Errors Appear**
```
[STREAM-A][W-xxxxx] Send failed: BrokenPipeError: connection closed
[STREAM-A][W-xxxxx] Marking connection as closed, will attempt reconnect
[STREAM-A][W-xxxxx] Connection closed, attempting reconnection...
```
**Diagnosis**: Connection properly detected and attempting recovery  
**Expected**: Should see "Reconnection successful" followed by more transcripts

## Expected Output (Healthy System)

```
[STREAM-A][W-559b9fb9] === Worker thread STARTED ===
[TRANSCRIPT][FINAL] Stream A: Testing
[MIC] Stats: 478080 bytes total, 95616 bytes/sec
[STREAM-A][W-559b9fb9] Sent audio packet (iteration 50)
[HEALTH A] rx_age=0.00s enq_age=0.00s sent_age=0.00s q=8 drop=0 reconn=1
[TRANSCRIPT][FINAL] Stream A: This is a longer test
[STREAM-A][W-559b9fb9] Sent audio packet (iteration 100)
[MIC] Stats: 960000 bytes total, 96000 bytes/sec
[TRANSCRIPT][FINAL] Stream A: Still working after 30 seconds
[STREAM-A][W-559b9fb9] Sent audio packet (iteration 150)
[STREAM-A][W-559b9fb9] HEARTBEAT: iteration 600, queue size: 12, conn: True
[TRANSCRIPT][FINAL] Stream A: Working after 60 seconds
```

## Common Issues & Solutions

### Issue 1: Deepgram SDK Keepalive Not Working

**Symptoms**: 
- Heartbeats continue
- Audio packets being sent
- But no transcripts after ~30s
- No error messages

**Root Cause**: Deepgram SDK's built-in keepalive isn't actually keeping the connection alive

**Solution**: Increase fallback keepalive frequency or switch to explicit keepalive messages

**Code Change** (if needed):
```python
# In transcriber.py, line ~390
# Change from 8.0 to 5.0 seconds
if current_time - last_audio_sent > 5.0 and audio_queue and audio_queue.empty():
```

### Issue 2: Silent Worker Thread Death

**Symptoms**:
- Heartbeats stop appearing
- No error messages
- Process still running

**Root Cause**: Unhandled exception in worker thread

**Solution**: Check for any exceptions in try/catch blocks that might be swallowing errors

### Issue 3: Queue Backup

**Symptoms**:
- Heartbeat shows `queue size: 150` (full)
- `drop=XXX` increasing in HEALTH logs

**Root Cause**: Deepgram not consuming audio fast enough, queue fills up

**Solution**: 
- Check network connectivity
- Verify Deepgram API key is valid
- Check Deepgram service status

## Next Steps After Diagnosis

1. **Run the 60-second test** and capture full console output
2. **Identify which scenario** matches the observed behavior
3. **Report findings** with specific log excerpts showing:
   - Last successful transcript timestamp
   - Heartbeat messages (or lack thereof)
   - Audio packet send messages (or lack thereof)
   - Any error messages

This will pinpoint the exact failure mode and guide the fix.
