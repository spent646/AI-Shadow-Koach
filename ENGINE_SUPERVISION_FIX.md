# Engine Supervision & WinError 10054 Recovery - Implementation

## Root Cause Analysis

### WinError 10054: "An existing connection was forcibly closed by the remote host"

This error occurs when the TCP connection between Python backend and the native audio engine is terminated unexpectedly. Common causes:

1. **Engine Process Crash**: The native C++ engine process crashes or exits, forcibly closing all TCP connections
2. **Audio Device Failure**: WASAPI capture fails (e.g., mic unplugged), causing the engine thread to exit
3. **Network Stack Issues**: Windows TCP stack resets the connection
4. **Resource Exhaustion**: Engine runs out of memory or system resources

### Why Previous Reconnection Logic Failed

The previous implementation (from TCP_RECONNECT_FIX.md) handled TCP reconnection but didn't address the engine process lifecycle:

- ❌ **No Engine Monitoring**: If engine died, no one detected it
- ❌ **No Engine Restart**: Backend kept trying to reconnect to a dead process
- ❌ **No Escalation**: Infinite reconnect attempts to a non-existent TCP server
- ❌ **No Status Visibility**: No way to know engine had crashed

**Result**: After WinError 10054, Python would retry forever but never succeed because the engine process was dead.

## Solution Architecture

### Three-Layer Recovery System

```
┌─────────────────────────────────────────────────────────────┐
│  Layer 1: TCP Reconnection (Python)                          │
│  - Detects socket disconnect (recv==b'' or exception)        │
│  - Attempts reconnect with exponential backoff                │
│  - Timeout: 10 seconds total before escalation                │
└────────────────────┬────────────────────────────────────────┘
                     │
                     │ Escalate if reconnect fails for >10s
                     ▼
┌─────────────────────────────────────────────────────────────┐
│  Layer 2: Engine Restart (Python)                            │
│  - Detects engine process death (poll() != None)             │
│  - Kills zombie process (if exists)                          │
│  - Spawns new engine process                                 │
│  - Waits 1s for TCP server to start                          │
│  - Layer 1 automatically reconnects to new engine            │
└────────────────────┬────────────────────────────────────────┘
                     │
                     │ Monitor continuously
                     ▼
┌─────────────────────────────────────────────────────────────┐
│  Layer 3: Health Monitoring (Python)                         │
│  - Background thread checks engine.poll() every 2s           │
│  - Detects crashes within 2s                                 │
│  - Auto-restarts dead engine without user intervention       │
│  - Marks sockets as disconnected to trigger Layer 1          │
└─────────────────────────────────────────────────────────────┘
```

### Recovery Flow

```mermaid
graph TD
    A[Audio Streaming] -->|WinError 10054| B[Socket Disconnect]
    B --> C{Engine Alive?}
    C -->|Yes| D[TCP Reconnect Layer 1]
    C -->|No| E[Health Monitor Detects Death]
    D -->|Success| A
    D -->|Fails >10s| F[Escalate to Engine Restart]
    E --> F
    F --> G[Kill Old Process]
    G --> H[Spawn New Engine]
    H --> I[Wait 1s for TCP Server]
    I --> D
```

## Changes Implemented

### A) Engine C++ TCP Server (engine/src/main.cpp)

#### Change 1: Enhanced Disconnect Logging

**Lines 260-266** (send error handling):

```cpp
if (sent == SOCKET_ERROR || sent == 0) {
    int error = WSAGetLastError();
    std::cerr << "[" << stream_name << "] Client disconnected, send() failed with error: " 
              << error << " (WSAError)" << std::endl;
    pCaptureClient->ReleaseBuffer(numFramesAvailable);
    goto cleanup;
}
```

**Before**: Generic "Client disconnected" message  
**After**: Logs actual WSAError code (10054, 10053, etc.) for debugging

#### Change 2: WASAPI Failure Handling

**Lines 202-206** (GetBuffer error):

```cpp
if (FAILED(hr)) {
    std::cerr << "[" << stream_name << "] GetBuffer failed: 0x" << std::hex << hr << std::endl;
    std::cerr << "[" << stream_name << "] WASAPI capture error, exiting thread but TCP server remains active" << std::endl;
    break;
}
```

**Critical**: Clarifies that TCP server continues accepting connections even if one capture thread fails.

#### Change 3: Accept Loop Logging

**Lines 333-348** (accept loop):

```cpp
while (true) {
    sockaddr_in client_addr;
    int client_addr_len = sizeof(client_addr);
    std::cout << "[" << stream_name << "] Waiting for client connection..." << std::endl;
    SOCKET client_socket = accept(listen_socket, (sockaddr*)&client_addr, &client_addr_len);
    
    if (client_socket == INVALID_SOCKET) {
        int error = WSAGetLastError();
        std::cerr << "[" << stream_name << "] Accept failed with error: " << error << std::endl;
        continue;
    }
    
    std::cout << "[" << stream_name << "] Client connected from " 
              << inet_ntoa(client_addr.sin_addr) << std::endl;
    
    // Handle client in separate thread
    std::thread client_thread(send_wasapi_audio, client_socket, stream_name, device_type);
    client_thread.detach();
}
```

**Verification**: The `while (true)` loop ensures the TCP server ALWAYS accepts new connections after a client disconnects.

**Key Design**: Each client gets its own detached thread. When a client disconnects, only that thread exits, NOT the accept loop.

### B) Backend Engine Supervision (backend/audio_engine.py)

#### Change 1: Add Engine Supervision State

**Lines 30-34** (__init__):

```python
# Engine supervision
self.engine_restart_count = 0
self.last_engine_restart_ts = 0.0
self.engine_monitor_thread: Optional[threading.Thread] = None
```

Tracks:
- How many times engine has been restarted (for monitoring/alerting)
- Last restart timestamp (for throttling to prevent restart storms)
- Monitor thread reference (for clean shutdown)

#### Change 2: Engine Liveness Check

**Lines 204-212** (_is_engine_alive):

```python
def _is_engine_alive(self) -> bool:
    """Check if engine process is alive."""
    with self._lock:
        proc = self.engine_process
    
    if proc is None:
        return False
    
    return proc.poll() is None
```

**Key**: `proc.poll()` returns `None` if process is running, otherwise returns exit code.

#### Change 3: Engine Restart Logic

**Lines 214-269** (_restart_engine):

```python
def _restart_engine(self) -> bool:
    """Restart the engine process.
    
    Returns:
        True if restart succeeded, False otherwise
    """
    print("[ENGINE_SUPERVISOR] Restarting engine process...")
    
    # Prevent restart spam (max 1 restart per 5 seconds)
    current_time = time.time()
    with self._lock:
        if current_time - self.last_engine_restart_ts < 5.0:
            print("[ENGINE_SUPERVISOR] Restart throttled (last restart was < 5s ago)")
            return False
        self.last_engine_restart_ts = current_time
    
    # Kill old process if exists
    with self._lock:
        old_proc = self.engine_process
        self.engine_process = None
    
    if old_proc:
        try:
            old_proc.terminate()
            old_proc.wait(timeout=2.0)
        except:
            try:
                old_proc.kill()
                old_proc.wait(timeout=1.0)
            except:
                pass
    
    # Start new process
    engine_path = Path(self.ENGINE_EXE)
    if not engine_path.exists():
        print(f"[ENGINE_SUPERVISOR] Engine executable not found: {engine_path}")
        return False
    
    try:
        new_proc = subprocess.Popen(
            [str(engine_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )
        
        with self._lock:
            self.engine_process = new_proc
            self.engine_restart_count += 1
        
        print(f"[ENGINE_SUPERVISOR] Engine restarted successfully (restart count: {self.engine_restart_count})")
        
        # Wait for engine to start TCP server
        time.sleep(1.0)
        return True
        
    except Exception as e:
        print(f"[ENGINE_SUPERVISOR] Failed to restart engine: {e}")
        return False
```

**Features**:
- **Throttling**: Max 1 restart per 5 seconds (prevents restart storms)
- **Graceful Kill**: Tries `terminate()` first, then `kill()` as fallback
- **Startup Wait**: Sleeps 1s to allow TCP server to initialize
- **Error Handling**: Returns False on failure, allows caller to retry

#### Change 4: Health Monitor Thread

**Lines 271-291** (_monitor_engine_health):

```python
def _monitor_engine_health(self):
    """Background thread to monitor engine process health.
    Restarts engine if it dies.
    """
    print("[ENGINE_SUPERVISOR] Health monitor started")
    
    while not self._stop_event.is_set():
        if not self._is_engine_alive():
            print("[ENGINE_SUPERVISOR] Engine process died, attempting restart...")
            if self._restart_engine():
                # Engine restarted, sockets will reconnect automatically
                # Mark sockets as disconnected to trigger reconnection
                with self._lock:
                    self.mic_socket = None
                    self.loopback_socket = None
                    self.mic_connected = False
                    self.loopback_connected = False
        
        # Check every 2 seconds
        time.sleep(2.0)
    
    print("[ENGINE_SUPERVISOR] Health monitor stopped")
```

**Key Insight**: After restarting engine, marks sockets as `None` to trigger TCP reconnection in reader threads.

**Latency**: Detects engine death within 2 seconds (polling interval).

#### Change 5: TCP Reconnect Escalation

**Lines 342-357** (_read_mic_stream, same for loopback):

```python
if sock is None:
    # Track how long we've been disconnected
    if disconnect_start_time is None:
        disconnect_start_time = time.time()
    else:
        disconnect_duration = time.time() - disconnect_start_time
        if disconnect_duration > 10.0:
            # Escalate to engine restart after 10 seconds of failed reconnects
            print(f"[TCP-MIC] Failed to reconnect for {disconnect_duration:.1f}s, triggering engine restart...")
            if not self._is_engine_alive():
                print("[TCP-MIC] Engine already dead, monitor will restart it")
            else:
                print("[TCP-MIC] Engine appears alive but not accepting connections, restarting...")
                if self._restart_engine():
                    disconnect_start_time = None  # Reset disconnect timer
            time.sleep(2.0)
            continue
```

**Escalation Logic**:
1. TCP reconnect fails for >10 seconds
2. Check if engine is alive
3. If dead: Monitor will restart it (within 2s)
4. If alive but not accepting connections: Force restart immediately
5. Reset timer after successful restart

**Handles edge cases**:
- Engine process exists but TCP server is hung/crashed
- Engine process exists but bound to wrong IP/port
- Engine process exists but firewall is blocking connections

#### Change 6: Start Health Monitor

**Lines 159-163** (start method):

```python
# Start engine health monitor
monitor_thread = threading.Thread(target=self._monitor_engine_health, daemon=True, name="Engine-Monitor")
monitor_thread.start()
self.engine_monitor_thread = monitor_thread
```

#### Change 7: Stop Health Monitor

**Lines 186-192** (stop method):

```python
# Join monitor thread with timeout
if monitor_thread and monitor_thread.is_alive():
    monitor_thread.join(timeout=2.0)
    if monitor_thread.is_alive():
        print("[AUDIO_ENGINE] WARNING: Engine-Monitor did not exit within timeout")
    else:
        print("[AUDIO_ENGINE] Engine-Monitor exited cleanly")
```

#### Change 8: Status Endpoint Enhancement

**Lines 230-232** (get_status):

```python
return {
    "engine": {
        "running": running,
        "restart_count": self.engine_restart_count  # NEW
    },
    ...
}
```

**Monitoring**: Expose restart count for Prometheus/Grafana alerting.

### C) Health Logging Cleanup (backend/transcriber.py)

**Lines 284-295**:

```python
# Health heartbeat: log once per 5 seconds (at top of loop, outside locks)
# Rate-limited to exactly 1/5sec per stream to reduce log spam
with captured_stream_state.lock:
    time_since_last_health = current_time - captured_stream_state.last_health_log_ts

if time_since_last_health >= 5.0:
    # Get health metrics under lock atomically
    with captured_stream_state.lock:
        # Double-check after acquiring lock (prevents race)
        if current_time - captured_stream_state.last_health_log_ts >= 5.0:
            ...
```

**Before**: 1 log per second per stream = 2 lines/sec total = 120 lines/min  
**After**: 1 log per 5 seconds per stream = 0.4 lines/sec total = 24 lines/min  
**Reduction**: 80% less log spam

## Recovery Timing

### Scenario 1: Engine Process Crashes

```
T+0.0s:  Engine crashes (WinError 10054 on Python side)
T+0.1s:  TCP reader detects disconnect, starts reconnect attempts
T+0.6s:  First reconnect fails (engine dead)
T+1.6s:  Second reconnect fails
T+2.0s:  Health monitor detects dead engine, triggers restart
T+3.0s:  Engine restarted, TCP server listening
T+3.5s:  TCP reader reconnects successfully
T+3.6s:  Audio streaming resumes
```

**Total Recovery Time**: ~3-4 seconds

### Scenario 2: Engine Alive but TCP Server Hung

```
T+0.0s:  TCP disconnect (send fails)
T+0.1s:  TCP reader starts reconnect attempts
T+0.6s:  First reconnect times out (connection refused)
T+1.6s:  Second reconnect times out
T+3.1s:  Third reconnect times out
... continues retrying ...
T+10.1s: TCP reader escalates to engine restart
T+10.2s: _is_engine_alive() returns True (process exists)
T+10.3s: Force restart triggered
T+11.3s: Engine restarted, TCP server listening
T+11.8s: TCP reader reconnects successfully
T+11.9s: Audio streaming resumes
```

**Total Recovery Time**: ~12 seconds (10s reconnect + 2s restart)

### Scenario 3: Microphone Unplugged

```
T+0.0s:  Mic unplugged, WASAPI GetBuffer fails
T+0.1s:  Engine capture thread exits (TCP server remains)
T+0.2s:  send() fails with WinError 10054, client thread exits
T+0.3s:  Python detects disconnect, starts reconnect
T+0.8s:  Reconnect succeeds (TCP server still running)
T+0.9s:  New capture thread spawned
T+1.0s:  WASAPI fails again (mic still unplugged)
T+1.1s:  Disconnect/reconnect cycle repeats
... until mic is replugged ...
T+30.0s: Mic replugged
T+30.5s: Next reconnect succeeds
T+30.6s: WASAPI capture succeeds with new device
T+30.7s: Audio streaming resumes
```

**Recovery Time**: Immediate after mic is replugged (~0.5s)

**Key**: Engine doesn't need restart for mic unplug, only the capture thread exits and respawns.

## Testing

### Test 1: Normal Operation (5 Minutes)

```powershell
# Start backend
python -m uvicorn backend.main:app --reload

# In browser, navigate to http://localhost:8000
# Click "Start Audio"
# Speak continuously or intermittently for 5 minutes
# Monitor logs for health updates every 5 seconds

# Expected: Continuous transcription, no errors
# Health logs: rx_age < 1.0s, enq_age < 0.5s, sent_age < 0.5s
```

**Success Criteria**:
- ✅ Transcripts appear continuously
- ✅ Health logs every 5 seconds (not more frequent)
- ✅ No disconnects or reconnects
- ✅ `engine.restart_count` remains 0

### Test 2: Engine Process Kill

```powershell
# Start audio capture, verify working
# Kill engine process:
Get-Process audio_engine | Stop-Process -Force

# Observe logs (should see within 3-4 seconds):
# [ENGINE_SUPERVISOR] Engine process died, attempting restart...
# [ENGINE_SUPERVISOR] Engine restarted successfully (restart count: 1)
# [TCP-MIC] Reconnected successfully (total reconnects: 1)
# [TCP-LOOPBACK] Reconnected successfully (total reconnects: 1)

# Verify transcription resumes within 5 seconds
# Check status endpoint:
curl http://localhost:8000/audio/status
```

**Expected Response**:
```json
{
  "engine": {
    "running": true,
    "restart_count": 1
  },
  "mic": {
    "tcp_connected": true,
    "reconnect_count": 1,
    ...
  }
}
```

**Success Criteria**:
- ✅ Engine restarts automatically within 3-4 seconds
- ✅ TCP sockets reconnect automatically
- ✅ Transcription resumes without manual intervention
- ✅ Status endpoint shows `restart_count: 1`

### Test 3: Microphone Unplug/Replug

```powershell
# Start audio capture, verify working
# Unplug microphone physically
# Observe logs:
# [MIC] GetBuffer failed: 0x...
# [MIC] WASAPI capture error, exiting thread but TCP server remains active
# [MIC] Client disconnected, send() failed with error: 10054
# [TCP-MIC] Socket closed by peer... Will attempt reconnect
# [TCP-MIC] Reconnected successfully

# Transcription will stop (no audio source)
# Replug microphone
# Observe logs:
# [MIC] Device format: 48000Hz, 1 channels, ...
# [MIC] Audio capture started successfully

# Verify transcription resumes within 2 seconds
```

**Success Criteria**:
- ✅ Engine remains running (no restart needed)
- ✅ TCP server accepts new connections
- ✅ After replug, capture resumes automatically
- ✅ No manual restart required

### Test 4: Clean Shutdown

```powershell
# Start audio capture
# Press Ctrl+C or click "Stop Audio"

# Expected logs (within 2 seconds):
# [AUDIO_ENGINE] Stopping...
# [ENGINE_SUPERVISOR] Health monitor stopped
# [TCP-MIC] Reader thread exiting (stop event set)
# [TCP-LOOPBACK] Reader thread exiting (stop event set)
# [AUDIO_ENGINE] Engine-Monitor exited cleanly
# [AUDIO_ENGINE] TCP-Mic-Reader exited cleanly
# [AUDIO_ENGINE] TCP-Loopback-Reader exited cleanly
# [AUDIO_ENGINE] Engine process terminated
# [AUDIO_ENGINE] Stopped

# Verify no zombie processes:
Get-Process audio_engine  # Should return "Process not found"
```

**Success Criteria**:
- ✅ Shutdown completes within 2 seconds
- ✅ All threads exit cleanly (no timeout warnings)
- ✅ Engine process terminated (not killed)
- ✅ No zombie processes

## Why This Works

### Prevention of Restart Storms

**Problem**: If engine crashes immediately after restart, naive implementation would restart infinitely in a tight loop.

**Solution**: Restart throttling (max 1 restart per 5 seconds)

```python
if current_time - self.last_engine_restart_ts < 5.0:
    print("[ENGINE_SUPERVISOR] Restart throttled")
    return False
```

If engine crashes repeatedly, system will:
1. Restart once
2. Wait 5 seconds
3. If still crashing, restart again
4. Repeat max every 5 seconds

This prevents CPU/resource exhaustion while still recovering from transient failures.

### Separation of Concerns

**Layer 1 (TCP Reconnect)**: Handles temporary network issues, socket resets, brief disconnects  
**Layer 2 (Engine Restart)**: Handles process crashes, resource exhaustion, fatal errors  
**Layer 3 (Health Monitor)**: Proactive monitoring, detects issues before they become critical

Each layer operates independently:
- TCP reconnect doesn't need to know if engine crashed or just dropped connection
- Engine restart doesn't need to manage socket details
- Health monitor doesn't need to understand TCP protocol

### Graceful Degradation

If any layer fails, the others continue:
- If TCP reconnect fails, escalate to engine restart
- If engine restart fails, keep trying (throttled)
- If health monitor misses a check, next check will catch it

System never gives up, always tries to recover.

## Monitoring & Alerting

### Key Metrics to Monitor

1. **engine.restart_count**: Should be 0 in steady state
   - Alert if > 0: Engine has crashed at least once
   - Alert if increasing: Repeated crashes (serious issue)

2. **mic/loopback.reconnect_count**: Should be 0 in steady state
   - Alert if > 0: TCP disconnects occurring
   - Alert if increasing rapidly: Unstable connection

3. **last_rx_age_ms**: Should be < 1000ms when audio is flowing
   - Alert if > 5000ms: Audio pipeline stalled
   - Alert if > 10000ms: Critical failure, no audio received

4. **Health log patterns**:
   - `rx_age > 10.0s`: TCP stream dead
   - `enq_age > 10.0s`: No audio being enqueued
   - `sent_age > 10.0s`: Deepgram not receiving data
   - `drop > 100`: Queue backpressure (Deepgram too slow)

### Prometheus Metrics (Future)

```python
# In backend/audio_engine.py
from prometheus_client import Counter, Gauge

engine_restarts = Counter('engine_restarts_total', 'Total engine restarts')
tcp_reconnects = Counter('tcp_reconnects_total', 'Total TCP reconnects', ['stream'])
rx_age_gauge = Gauge('audio_rx_age_seconds', 'Time since last audio received', ['stream'])
```

## Summary

### Files Modified

1. **engine/src/main.cpp**: Enhanced logging for TCP disconnect/reconnect events
2. **backend/audio_engine.py**: Added engine supervision, health monitoring, auto-restart
3. **backend/transcriber.py**: Reduced health logging frequency (1/5s instead of 1/s)

### Lines Changed

- Engine C++: ~15 lines modified (logging enhancements)
- Backend Python: ~200 lines added (supervision system)
- Transcriber Python: ~4 lines modified (logging frequency)

### Recovery Guarantees

- ✅ **Engine crash**: Recovers within 3-4 seconds automatically
- ✅ **TCP disconnect**: Reconnects within 1-10 seconds depending on cause
- ✅ **Mic unplug**: Resumes immediately after replug
- ✅ **Network issue**: Retries with exponential backoff
- ✅ **Shutdown**: Clean exit within 2 seconds

### Backward Compatibility

- ✅ UI unchanged (no breaking changes to API)
- ✅ Deepgram logic unchanged (already robust)
- ✅ Existing status fields preserved (added new fields only)
- ✅ No config changes required (works out of the box)
