# MIC TCP Diagnostic Fix - Quick Summary

## Problem

**MIC TCP stream (port 17711) drops** with WinError 10054, then reconnect attempts time out forever.  
**LOOPBACK stream (port 17712) stays alive**.

This is **NOT** a Deepgram/keepalive issue. This is an **engine-side MIC TCP server problem**.

## Solution

### Enhanced Logging (Engine C++)

Added comprehensive lifecycle logging to track exactly what's happening:

**Capture thread lifecycle**:
```
[MIC] === Capture thread STARTED ===
[MIC] Device format: 48000Hz, 1 channels, 16 bits
[MIC] Audio capture started successfully
... (on disconnect) ...
[MIC] send() failed with WSAError 10054 (WSAECONNRESET - Connection reset by peer)
[MIC] === Capture thread EXITING (client disconnected) ===
[MIC] (TCP server remains active and will accept new connections)
[MIC] === Capture thread STOPPED (cleanup complete) ===
```

**Accept loop tracking**:
```
[MIC] === TCP Server thread STARTED ===
[MIC] TCP server listening on 127.0.0.1:17711
[MIC] === Waiting for client connection (accept loop iteration 1) ===
[MIC] === Client connected from 127.0.0.1 (connection #1) ===
[MIC] Capture thread spawned and detached, accept loop continues...
[MIC] === Waiting for client connection (accept loop iteration 2) ===
... (Python reconnects) ...
[MIC] === Client connected from 127.0.0.1 (connection #2) ===
```

**Key additions**:
- ✅ Connection count tracking (proves if reconnections are accepted)
- ✅ Accept loop iteration count (proves loop is running)
- ✅ WSAError code translation (10054 = connection reset, 10053 = aborted)
- ✅ SO_REUSEADDR socket option (allows immediate rebind)
- ✅ Explicit confirmation that accept loop continues after disconnect

### Backend Changes

- ✅ Increased reconnect escalation timeout: 10s → **15s**
- ✅ Status endpoint already exposes `mic_connected` and `loopback_connected`

## Quick Test (5 minutes)

### Step 1: Rebuild Engine
```powershell
cd engine/build
cmake --build . --config Release
cd ../..
```

### Step 2: Start Backend
```powershell
python -m uvicorn backend.main:app --reload
```

### Step 3: Test Silent MIC (No Speech)
1. Open http://localhost:8000
2. Click "Start Audio"
3. **DO NOT SPEAK** into microphone
4. Wait 5 minutes
5. Monitor logs

**Success**: MIC capture thread does NOT exit during silence. Health logs show `rx_age < 1.0s`.

**Failure** (if bug exists): Logs show "Capture thread EXITING" followed by accept loop waiting but never accepting new connection.

### Step 4: Force Reconnect Test
1. Start audio, speak to verify working
2. Ctrl+C (kill backend)
3. Restart backend, click "Start Audio"
4. Speak to verify working

**Success**: Logs show connection count increment (connection #1 → #2).

## Diagnostic Checklist

The enhanced logs will answer these questions:

| Question | What to Look For |
|----------|------------------|
| Does capture thread exit? | "[MIC] === Capture thread EXITING (reason) ===" |
| Does accept loop continue? | Accept loop iteration count incrementing |
| Does accept() succeed? | "[MIC] === Client connected (connection #N) ===" |
| What's the exit reason? | WASAPI error, client disconnect, no device, etc. |
| What's the WSAError? | 10054 (reset), 10053 (aborted), 10061 (refused) |

## Expected Outcome

**If accept loop is working**:
- After disconnect, logs show "Waiting for client connection (accept loop iteration N)"
- When Python reconnects, logs show "Client connected (connection #N+1)"
- New capture thread starts
- MIC stream resumes

**If accept loop is stuck** (the bug):
- After disconnect, logs show "Waiting..." but iteration count never changes
- OR logs show "Accept failed with WSAError X"
- OR logs don't show "Client connected" when Python tries to reconnect

**This will pinpoint the exact failure location**.

## Files Modified

1. `engine/src/main.cpp` (+50 lines)
   - Comprehensive lifecycle logging
   - SO_REUSEADDR socket option
   - Accept loop iteration tracking
   - WSAError code translation

2. `backend/audio_engine.py` (2 lines)
   - Reconnect escalation timeout: 10s → 15s

## Next Action

Run the 5-minute silent test to see if MIC drops without speech. The logs will show exactly what's happening.
