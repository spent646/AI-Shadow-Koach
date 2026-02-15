# MIC TCP Stream Drop Fix - Implementation

## Problem Identified

**Symptom**: MIC TCP stream (port 17711) drops with WinError 10054, then reconnect attempts time out indefinitely. LOOPBACK (port 17712) remains alive.

**Root Cause**: Not a Deepgram/keepalive issue. This is an **engine-side MIC TCP server lifecycle problem**:
1. MIC capture thread exits (WASAPI error, device issue, or send failure)
2. Engine closes client socket (remote host forcibly closes connection → WinError 10054 on Python side)
3. Accept loop should continue accepting new connections, but something prevents reconnection

**Key Observation**: Issue is specific to MIC, not LOOPBACK. This suggests:
- MIC device might be unavailable or failing more often
- MIC capture thread might exit more frequently (silence doesn't produce data the same way system audio does)
- TCP server accept loop might be failing to accept new MIC connections

## Solution Implemented

### A) Engine C++ Comprehensive Logging & Robustness

Added detailed lifecycle logging to track exactly what's happening:

#### 1. Capture Thread Lifecycle Logging

**Entry point** (line 59):
```cpp
std::cout << "[" << stream_name << "] === Capture thread STARTED ===" << std::endl;
```

**Exit points** with reasons:
- COM initialization failed
- Device enumerator failed
- No audio device available
- WASAPI GetBuffer error
- Client disconnected (send failure)
- Normal cleanup

Each exit logs:
```cpp
std::cerr << "[" << stream_name << "] === Capture thread EXITING (reason) ===" << std::endl;
std::cerr << "[" << stream_name << "] (TCP server remains active and will accept new connections)" << std::endl;
```

#### 2. Enhanced send() Failure Logging

**Before**:
```cpp
std::cerr << "[" << stream_name << "] Client disconnected, send() failed with error: " << error << std::endl;
```

**After** (lines 263-272):
```cpp
int error = WSAGetLastError();
std::cerr << "[" << stream_name << "] send() failed with WSAError " << error;
if (error == 10054) {
    std::cerr << " (WSAECONNRESET - Connection reset by peer)";
} else if (error == 10053) {
    std::cerr << " (WSAECONNABORTED - Software caused connection abort)";
}
std::cerr << std::endl;
```

This explicitly identifies WinError 10054 as "Connection reset by peer".

#### 3. Accept Loop Iteration Tracking

**Before**: Single log "Waiting for client connection"

**After** (lines 359-362):
```cpp
int connection_count = 0;
while (true) {
    std::cout << "[" << stream_name << "] === Waiting for client connection (accept loop iteration " 
              << (connection_count + 1) << ") ===" << std::endl;
    
    SOCKET client_socket = accept(listen_socket, ...);
    
    if (client_socket == INVALID_SOCKET) {
        std::cerr << "[" << stream_name << "] Accept failed with WSAError " << error << std::endl;
        std::cerr << "[" << stream_name << "] (Will retry accept - TCP server remains active)" << std::endl;
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
        continue;
    }
    
    connection_count++;
    std::cout << "[" << stream_name << "] === Client connected (connection #" << connection_count << ") ===" << std::endl;
    
    std::thread client_thread(send_wasapi_audio, client_socket, stream_name, device_type);
    client_thread.detach();
    
    std::cout << "[" << stream_name << "] Capture thread spawned and detached, accept loop continues..." << std::endl;
}
```

**Key Features**:
- Tracks connection count (helps identify if reconnections are being accepted)
- Logs every accept() iteration (proves accept loop is running)
- Logs when capture thread is spawned and detached
- Logs explicit confirmation that accept loop continues

#### 4. SO_REUSEADDR Socket Option

**Added** (lines 319-322):
```cpp
int reuse = 1;
if (setsockopt(listen_socket, SOL_SOCKET, SO_REUSEADDR, (char*)&reuse, sizeof(reuse)) < 0) {
    std::cerr << "[" << stream_name << "] WARNING: Failed to set SO_REUSEADDR" << std::endl;
}
```

**Purpose**: Allows immediate socket rebind after client disconnect. Prevents "Address already in use" errors that could block new connections.

#### 5. TCP Server Thread Lifecycle

**Added** (line 301):
```cpp
std::cout << "[" << stream_name << "] === TCP Server thread STARTED ===" << std::endl;
```

This confirms the TCP server thread itself is running (separate from capture threads).

### B) Backend Reconnect Escalation Timeout

**Changed** from 10 seconds to **15 seconds** (lines 348 and 463):

```python
if disconnect_duration > 15.0:
    # Escalate to engine restart after 15 seconds of failed reconnects
    print(f"[TCP-MIC] Failed to reconnect for {disconnect_duration:.1f}s, triggering engine restart...")
```

**Rationale**: 
- Gives more time for transient network/device issues to resolve
- Prevents premature engine restarts (which take 1-2 seconds and disrupt LOOPBACK if it's working)
- 15s is acceptable latency for recovery from serious failures

### C) Status Endpoint Already Exposed

The `/audio/status` endpoint already includes:

```json
{
  "engine": {
    "running": true,
    "restart_count": 0
  },
  "mic": {
    "tcp_connected": true,     // ✅ Already exposed
    "bytes_received": 123456,
    "reconnect_count": 0,
    "last_rx_age_ms": 45.2
  },
  "loopback": {
    "tcp_connected": true,     // ✅ Already exposed
    "bytes_received": 78910,
    "reconnect_count": 0,
    "last_rx_age_ms": 102.5
  }
}
```

`tcp_connected` reflects `mic_connected` and `loopback_connected` flags, which are updated by the reader threads.

## Diagnostic Flow

With the new logging, we can now diagnose exactly what's happening:

### Normal Operation (MIC active)

```
[MIC] === TCP Server thread STARTED ===
[MIC] TCP server listening on 127.0.0.1:17711
[MIC] === Waiting for client connection (accept loop iteration 1) ===
[MIC] === Client connected from 127.0.0.1 (connection #1) ===
[MIC] Capture thread spawned and detached, accept loop continues...
[MIC] === Waiting for client connection (accept loop iteration 2) ===
[MIC] === Capture thread STARTED ===
[MIC] Device format: 48000Hz, 1 channels, 16 bits
[MIC] Audio capture started successfully
[MIC] Sent 19200 bytes
[MIC] Sent 38400 bytes
...
```

### MIC Disconnect Scenario

```
[MIC] send() failed with WSAError 10054 (WSAECONNRESET - Connection reset by peer)
[MIC] === Capture thread EXITING (client disconnected) ===
[MIC] (TCP server remains active and will accept new connections)
[MIC] === Capture thread STOPPED (cleanup complete) ===
[MIC] === Waiting for client connection (accept loop iteration 2) ===
```

**What we should see**:
- Capture thread exits
- Accept loop continues waiting for connection #2
- Python reconnects
- Connection #2 accepted
- New capture thread spawned

**What we might see if there's a bug**:
- Capture thread exits
- Accept loop logs "Waiting..." but never logs "Client connected"
- This would indicate accept() is blocking or failing

### MIC Device Unavailable

```
[MIC] === Capture thread STARTED ===
[MIC] Failed to get default audio endpoint: 0x80070490
[MIC] === Capture thread EXITING (no audio device available) ===
[MIC] (TCP server remains active and will accept new connections)
[MIC] === Capture thread STOPPED (cleanup complete) ===
[MIC] === Waiting for client connection (accept loop iteration 2) ===
```

### Accept Loop Failure (if this happens, it's the bug)

```
[MIC] === Waiting for client connection (accept loop iteration 2) ===
[MIC] Accept failed with WSAError 10022
[MIC] (Will retry accept - TCP server remains active)
[MIC] === Waiting for client connection (accept loop iteration 3) ===
```

## Testing Instructions

### Test 1: 5 Minutes Silent (No Mic Speech)

**Goal**: Verify MIC stream doesn't drop during silence

```powershell
# Rebuild engine
cd engine/build
cmake --build . --config Release
cd ../..

# Start backend
python -m uvicorn backend.main:app --reload

# In browser: http://localhost:8000
# Click "Start Audio"
# DO NOT SPEAK into mic
# Wait 5 minutes
# Monitor logs
```

**Expected Logs** (MIC should remain connected):
```
[MIC] === TCP Server thread STARTED ===
[MIC] === Waiting for client connection (accept loop iteration 1) ===
[MIC] === Client connected (connection #1) ===
[MIC] === Capture thread STARTED ===
[MIC] Device format: 48000Hz, 1 channels, 16 bits
[MIC] Audio capture started successfully
... (every 5 seconds) ...
[HEALTH A] rx_age=0.05s enq_age=0.08s sent_age=0.10s q=1 drop=0 reconn=0
```

**Success Criteria**:
- ✅ MIC capture thread does NOT exit during 5 minutes of silence
- ✅ Health logs show `rx_age < 1.0s` (audio frames still being sent, even if silent)
- ✅ No "Capture thread EXITING" messages
- ✅ Connection count remains 1

**Failure Indicator** (if bug still exists):
```
[MIC] === Capture thread EXITING (WASAPI GetBuffer error) ===
[MIC] === Waiting for client connection (accept loop iteration 2) ===
... (Python tries to reconnect) ...
... (Accept never logs "Client connected") ...
```

### Test 2: Force Disconnect and Verify Recovery

**Goal**: Verify MIC TCP server accepts new connections after disconnect

```powershell
# Start audio capture (Test 1)
# Speak a sentence to verify MIC working
# Kill Python backend: Ctrl+C
# Wait 2 seconds
# Restart backend: python -m uvicorn backend.main:app --reload
# Click "Start Audio" again
# Speak to verify MIC working
```

**Expected Logs**:
```
[MIC] send() failed with WSAError 10054 (WSAECONNRESET - Connection reset by peer)
[MIC] === Capture thread EXITING (client disconnected) ===
[MIC] === Capture thread STOPPED (cleanup complete) ===
[MIC] === Waiting for client connection (accept loop iteration 2) ===
... (after backend restart) ...
[MIC] === Client connected (connection #2) ===
[MIC] Capture thread spawned and detached, accept loop continues...
[MIC] === Capture thread STARTED ===
```

**Success Criteria**:
- ✅ Connection count increments from 1 to 2
- ✅ Accept loop accepts new connection
- ✅ New capture thread starts
- ✅ Transcription works after reconnect

### Test 3: Monitor Status Endpoint During Disconnect

```powershell
# Start audio capture
# In a separate terminal, monitor status:
while ($true) {
    $status = Invoke-RestMethod -Uri "http://localhost:8000/audio/status"
    Write-Host "MIC connected: $($status.mic.tcp_connected), Reconnects: $($status.mic.reconnect_count)"
    Start-Sleep -Seconds 2
}

# Kill engine: Get-Process audio_engine | Stop-Process -Force
# Watch status transition from true → false → true
```

**Expected Status Transitions**:
```
MIC connected: True, Reconnects: 0
MIC connected: True, Reconnects: 0
... (engine killed) ...
MIC connected: False, Reconnects: 0
MIC connected: False, Reconnects: 0
... (engine restarts) ...
MIC connected: False, Reconnects: 0
MIC connected: True, Reconnects: 1
MIC connected: True, Reconnects: 1
```

## Key Diagnostic Questions

If MIC still drops, the logs will answer:

1. **Does the capture thread exit?** 
   - Look for "Capture thread EXITING"
   - If yes, note the reason (WASAPI error, client disconnect, device unavailable)

2. **Does the accept loop continue?**
   - Look for "Waiting for client connection (accept loop iteration N)"
   - If N increments, accept loop is running
   - If N stays same, accept loop is stuck

3. **Does accept() succeed?**
   - Look for "Client connected (connection #N)"
   - If yes, TCP server is working
   - If no, accept() is failing or blocking

4. **What's the WSAError code?**
   - 10054 = Connection reset by peer (client disconnect)
   - 10053 = Connection aborted
   - 10061 = Connection refused (client can't connect)
   - 10022 = Invalid argument (socket in bad state)

## Comparison: MIC vs LOOPBACK

Both streams use identical code (`handle_stream()` and `send_wasapi_audio()`), so differences must come from:

1. **Device availability**: MIC might be unplugged or disabled
2. **Audio data**: MIC produces silence more often than LOOPBACK (system audio is usually active)
3. **WASAPI behavior**: Microphone capture vs loopback capture might handle silence differently

The enhanced logging will reveal which of these is the issue.

## Files Modified

1. **engine/src/main.cpp** (+50 lines of logging, +SO_REUSEADDR)
2. **backend/audio_engine.py** (2 lines: 10s → 15s timeout)

## Expected Outcome

After these changes:

1. **Logs will show exact MIC lifecycle**: When it starts, why it exits, if accept loop continues
2. **SO_REUSEADDR ensures** port 17711 can be immediately rebound after disconnect
3. **15s timeout gives more time** for transient issues to resolve before restarting engine
4. **Accept loop iteration count** proves whether accept() is actually being called

If MIC still drops and doesn't reconnect, the logs will show exactly where the failure is:
- Capture thread not exiting → Problem in Python reader thread
- Capture thread exiting, accept loop stuck → Problem in accept() call
- Accept loop continuing but not accepting → Problem in Python connect() call
- Accept accepting but new capture thread failing → Problem in WASAPI initialization

This systematic logging will pinpoint the exact failure point.
