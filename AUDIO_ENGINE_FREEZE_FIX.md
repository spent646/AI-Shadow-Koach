# Audio Engine Freeze Fix - v2.2

## Problem
The audio engine would freeze where both `[MIC] Stats` and `[LOOPBACK] Stats` would stop printing. This indicated that the capture loop was blocking on the socket `send()` call when the Python backend was slow or stalled.

## Root Cause
The blocking `send()` call on line 295 would indefinitely block the entire capture thread if:
- The Python backend's TCP receive buffer filled up
- The backend was processing slowly
- Network congestion occurred

This caused the entire capture loop to stall, preventing stats from printing and audio from being captured.

## Solution
Implemented non-blocking network I/O with backpressure handling to guarantee that audio capture threads NEVER block on network operations.

### Changes Made

#### 1. Added Constants (Lines 29-31)
```cpp
const int SEND_TIMEOUT_MS = 100;        // Socket send timeout to prevent blocking
const int MAX_SILENT_SEND_SEC = 2;      // Disconnect if no successful sends for this long
```

#### 2. Created Send Result Enum (Lines 37-41)
```cpp
enum SendResult {
    SEND_OK,
    SEND_DROPPED,      // Backpressure, frame dropped
    SEND_DISCONNECTED  // Client connection lost
};
```

#### 3. Implemented `send_all_with_timeout()` Helper (Lines 59-95)
A robust send function that:
- Attempts to send the entire buffer
- Handles timeout errors (`WSAETIMEDOUT`, `WSAEWOULDBLOCK`, `WSAENOBUFS`) as backpressure → drops frame
- Handles connection errors (`WSAECONNRESET`, `WSAECONNABORTED`, `WSAENOTCONN`) as disconnection
- Returns appropriate result code without blocking

#### 4. Configured Socket Options (Lines 472-489)
On each accepted client connection:
- Set `SO_SNDTIMEO` to 100ms to prevent indefinite blocking
- Set `TCP_NODELAY` to disable Nagle's algorithm for lower latency
- Both options have error handling with warnings

#### 5. Updated Capture Loop (Lines 236-286)
**Tracking Variables:**
- `last_successful_send` - timestamp of last successful send
- `total_frames_dropped` - cumulative drop counter
- `frames_dropped_since_last_log` - drops in current 5s window

**Send Logic:**
- Replaced raw `send()` with `send_all_with_timeout()`
- On `SEND_DISCONNECTED`: exit cleanly with stats
- On `SEND_DROPPED`: increment drop counters, continue capture
- On `SEND_OK`: update last successful send time, track bytes

**Stall Detection:**
- If no successful sends for 2+ seconds, disconnect client
- Prevents zombie connections from blocking indefinitely

**Stats Logging (Lines 274-286):**
- Now prints every 5 seconds **regardless of send status**
- Stats moved outside the send loop (key fix!)
- Shows drop count if any frames were dropped
- Format: `[MIC] Backpressure: dropped N frames in last 5s (total drops: M)`

#### 6. Enhanced Exit Logging
All exit paths now log:
- Exit reason (disconnected, stalled, WASAPI error)
- Total bytes sent
- Total frames dropped
- Clear status messages

#### 7. Updated Version Banner (Line 503)
```
Audio Engine v2.2 - WASAPI Capture
Network send mode: timeout=100ms drop-on-backpressure
```

## Behavioral Changes

### Before (v2.1)
- Capture loop would block indefinitely on slow backend
- Stats would stop printing
- No visibility into network issues
- No backpressure handling
- Entire engine appeared frozen

### After (v2.2)
- Capture loop **never blocks** on network I/O
- Stats print every 5 seconds no matter what
- Drops audio frames on backpressure (logged)
- Disconnects stalled clients after 2s
- Comprehensive logging of all network issues
- Engine continues running even if backend fails

## Testing Instructions

### Basic Test
```powershell
python -m backend.main
# Click "Start Audio"
# Speak + play YouTube audio for 5+ minutes
# Verify stats print continuously
```

### Stress Test (Simulate Backend Stall)
1. Start the system normally
2. Pause the Python debugger or add artificial delays in `audio_engine.py`
3. **Expected behavior:**
   - Engine continues printing stats
   - Shows "Backpressure: dropped N frames" messages
   - After 2s of no successful sends, disconnects client
   - Accept loop immediately ready for reconnection

### Success Criteria
✅ Stats print every 5 seconds forever  
✅ No freezing even if backend stalls  
✅ Drop counters increment under backpressure  
✅ Clean disconnection on stalls (2s timeout)  
✅ Auto-reconnect when backend recovers  

## Files Modified
- `engine/src/main.cpp` - Complete rewrite of send logic with backpressure handling
- `engine/build/Release/audio_engine.exe` - Rebuilt with new code

## Deployment
The new `audio_engine.exe` is already built and ready to use. No backend changes required.

## Performance Impact
- Minimal CPU overhead from timeout checks
- Dropped frames are acceptable for voice (20ms chunks)
- TCP_NODELAY reduces latency slightly
- No impact on normal operation, only helps under backpressure

## Future Improvements (Optional)
- Configurable send timeout via command line
- Metrics endpoint for monitoring drops/disconnects
- Circular buffer for frame dropping strategy
- Reconnection backoff in engine (currently handled by backend)
