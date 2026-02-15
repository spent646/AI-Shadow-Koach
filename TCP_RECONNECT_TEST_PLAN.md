# TCP Reconnection Fix - Test Plan

## Overview

This document provides step-by-step test instructions to verify the TCP reader thread reconnection fix works correctly.

## Prerequisites

- Python 3.8+ installed
- Audio engine built (`engine/build/audio_engine.exe` exists)
- Dependencies installed (`pip install -r requirements.txt`)
- Microphone connected (for audio capture testing)

## Quick Verification

```powershell
# Run automated quick test
.\test_quick.ps1
```

This should:
1. Start backend server
2. Start audio capture
3. Verify bytes increasing
4. Stop cleanly

If this passes, proceed to manual tests below.

---

## Test 1: Normal Operation

**Goal**: Verify system works normally with reconnection logic in place.

### Steps

1. **Start Backend**
   ```powershell
   python -m uvicorn backend.main:app --reload
   ```

2. **Open Browser**
   - Navigate to http://localhost:8000
   - UI should load successfully

3. **Check Status (Before Start)**
   ```powershell
   curl http://localhost:8000/audio/status
   ```
   
   **Expected Response**:
   ```json
   {
     "engine": {"running": false},
     "mic": {
       "tcp_connected": false,
       "bytes_received": 0,
       "reconnect_count": 0,
       "last_rx_age_ms": null
     },
     "loopback": {
       "tcp_connected": false,
       "bytes_received": 0,
       "reconnect_count": 0,
       "last_rx_age_ms": null
     }
   }
   ```

4. **Start Audio Capture**
   - Click "Start Audio" button in UI
   - Watch console logs

   **Expected Logs**:
   ```
   [TCP-MIC] Reader thread started
   [TCP-LOOPBACK] Reader thread started
   ```

5. **Check Status (After Start)**
   ```powershell
   curl http://localhost:8000/audio/status
   ```
   
   **Expected Response**:
   ```json
   {
     "engine": {"running": true},
     "mic": {
       "tcp_connected": true,
       "bytes_received": 0,
       "reconnect_count": 0,
       "last_rx_age_ms": null
     },
     "loopback": {
       "tcp_connected": true,
       "bytes_received": 0,
       "reconnect_count": 0,
       "last_rx_age_ms": null
     }
   }
   ```

6. **Speak into Microphone**
   - Say: "Testing microphone audio capture"
   - Watch UI for transcript events
   - Watch console logs

   **Expected Logs** (every second):
   ```
   [HEALTH A] rx_age=0.12s enq_age=0.15s sent_age=0.18s q=2 drop=0 reconn=0
   [HEALTH B] rx_age=0.14s enq_age=0.16s sent_age=0.19s q=1 drop=0 reconn=0
   ```

   **Expected UI**:
   - Interim transcripts appear (gray background)
   - Final transcripts appear (white background)

7. **Check Status (During Audio)**
   ```powershell
   curl http://localhost:8000/audio/status
   ```
   
   **Expected Response**:
   ```json
   {
     "engine": {"running": true},
     "mic": {
       "tcp_connected": true,
       "bytes_received": 123456,  // Increasing
       "reconnect_count": 0,      // Still 0 (no disconnects)
       "last_rx_age_ms": 45.2     // < 1000ms when speaking
     },
     "loopback": {
       "tcp_connected": true,
       "bytes_received": 78910,   // Increasing
       "reconnect_count": 0,
       "last_rx_age_ms": 102.5    // < 1000ms when speaking
     }
   }
   ```

8. **Verify Continuous Operation**
   - Leave running for 5 minutes
   - Speak every 30 seconds
   - Watch health logs: `rx_age` should reset to <1s after each speech

### Success Criteria

✅ Transcripts appear in UI  
✅ Health logs show rx_age <1s when speaking  
✅ bytes_received continuously increases  
✅ reconnect_count remains 0  
✅ tcp_connected remains true  

---

## Test 2: Engine Process Kill Recovery

**Goal**: Verify system recovers automatically when engine process crashes or is killed.

### Steps

1. **Start System**
   - Follow Test 1 steps 1-6
   - Verify audio capture is working

2. **Kill Engine Process**
   ```powershell
   # In a separate PowerShell window
   Get-Process audio_engine | Stop-Process -Force
   ```

3. **Observe Logs**
   
   **Expected Logs** (within 1 second):
   ```
   [TCP-MIC] Connection error (ConnectionResetError): [WinError 10054] An existing connection was forcibly closed by the remote host. Will attempt reconnect.
   [TCP-LOOPBACK] Connection error (ConnectionResetError): [WinError 10054] An existing connection was forcibly closed by the remote host. Will attempt reconnect.
   [TCP-MIC] Socket disconnected, attempting reconnect...
   [TCP-LOOPBACK] Socket disconnected, attempting reconnect...
   [TCP-MIC] Connection attempt 1/3 failed: [WinError 10061] No connection could be made because the target machine actively refused it.. Retry in 0.5s
   [TCP-LOOPBACK] Connection attempt 1/3 failed: [WinError 10061] No connection could be made because the target machine actively refused it.. Retry in 0.5s
   [TCP-MIC] Connection attempt 2/3 failed: [WinError 10061] No connection could be made because the target machine actively refused it.. Retry in 1.0s
   [TCP-LOOPBACK] Connection attempt 2/3 failed: [WinError 10061] No connection could be made because the target machine actively refused it.. Retry in 1.0s
   [TCP-MIC] Connection attempt 3/3 failed: [WinError 10061] No connection could be made because the target machine actively refused it.. Retry in 2.0s
   [TCP-LOOPBACK] Connection attempt 3/3 failed: [WinError 10061] No connection could be made because the target machine actively refused it.. Retry in 2.0s
   ```

4. **Check Status (During Disconnect)**
   ```powershell
   curl http://localhost:8000/audio/status
   ```
   
   **Expected Response**:
   ```json
   {
     "engine": {"running": false},  // Process killed
     "mic": {
       "tcp_connected": false,      // Disconnected
       "bytes_received": 123456,
       "reconnect_count": 0,         // Not yet reconnected
       "last_rx_age_ms": 5432.1      // Increasing (no new data)
     },
     "loopback": {
       "tcp_connected": false,
       "bytes_received": 78910,
       "reconnect_count": 0,
       "last_rx_age_ms": 5401.8
     }
   }
   ```

5. **Restart Engine Manually**
   
   **Option A: Restart via UI** (if auto-restart implemented):
   - Click "Stop Audio"
   - Click "Start Audio"
   
   **Option B: Manual restart** (current implementation):
   - The engine process is dead
   - Reader threads keep trying to reconnect (logs show retry attempts)
   - To resume: Click "Stop Audio", then "Start Audio" in UI

6. **Observe Reconnection Logs**
   
   **Expected Logs** (after engine restarts):
   ```
   [TCP-MIC] Connected to port 17711
   [TCP-MIC] Reconnected successfully (total reconnects: 1)
   [TCP-LOOPBACK] Connected to port 17712
   [TCP-LOOPBACK] Reconnected successfully (total reconnects: 1)
   ```

7. **Check Status (After Reconnect)**
   ```powershell
   curl http://localhost:8000/audio/status
   ```
   
   **Expected Response**:
   ```json
   {
     "engine": {"running": true},
     "mic": {
       "tcp_connected": true,       // Reconnected
       "bytes_received": 123456,    // Starts increasing again
       "reconnect_count": 1,        // Incremented
       "last_rx_age_ms": 45.2       // Reset to <1s
     },
     "loopback": {
       "tcp_connected": true,
       "bytes_received": 78910,
       "reconnect_count": 1,
       "last_rx_age_ms": 102.5
     }
   }
   ```

8. **Verify Transcription Resumes**
   - Speak into microphone
   - Verify transcripts appear in UI
   - Verify health logs show rx_age <1s

### Success Criteria

✅ Logs show explicit disconnect reason (ConnectionResetError)  
✅ Reconnection attempts logged with backoff delays  
✅ After engine restart, reconnection succeeds automatically  
✅ reconnect_count incremented to 1  
✅ Transcription resumes after reconnect  
✅ No duplicate reader threads spawned  

### Note on Current Implementation

**Important**: The current implementation does **NOT** auto-restart the engine process. When the engine crashes/is killed, the reader threads will keep trying to reconnect until:
1. You manually restart the engine by clicking "Stop Audio" → "Start Audio" in UI, OR
2. You implement engine process monitoring (future enhancement)

The key verification is that:
- Reader threads **do not exit** (they keep retrying)
- When engine is available again, they **reconnect automatically**
- No manual code changes or restarts needed

---

## Test 3: Socket Close Simulation

**Goal**: Verify system recovers from socket close (recv returns b'').

### Steps

1. **Start System**
   - Follow Test 1 steps 1-6
   - Verify audio capture is working

2. **Simulate Socket Close**
   
   **Option A: Modify Engine C++ Code**:
   ```cpp
   // In engine/src/main.cpp, add:
   std::this_thread::sleep_for(std::chrono::seconds(10));
   // Then close both sockets
   close(mic_socket);
   close(loopback_socket);
   ```
   
   **Option B: Use Network Simulation Tool**:
   - Block TCP ports 17711 and 17712 using Windows Firewall
   - Wait 10 seconds
   - Unblock ports

3. **Observe Logs**
   
   **Expected Logs** (when socket closed):
   ```
   [TCP-MIC] Socket closed by peer (0 bytes received). Will attempt reconnect.
   [TCP-LOOPBACK] Socket closed by peer (0 bytes received). Will attempt reconnect.
   [TCP-MIC] Socket disconnected, attempting reconnect...
   [TCP-LOOPBACK] Socket disconnected, attempting reconnect...
   [TCP-MIC] Connected to port 17711
   [TCP-MIC] Reconnected successfully (total reconnects: 1)
   [TCP-LOOPBACK] Connected to port 17712
   [TCP-LOOPBACK] Reconnected successfully (total reconnects: 1)
   ```

4. **Verify Transcription Resumes**
   - Speak into microphone
   - Verify transcripts appear in UI
   - Verify health logs show rx_age <1s

### Success Criteria

✅ Logs show "Socket closed by peer (0 bytes received)"  
✅ Reconnection succeeds within 5 seconds  
✅ reconnect_count incremented  
✅ Transcription resumes  

---

## Test 4: Clean Shutdown

**Goal**: Verify system shuts down cleanly within 2 seconds.

### Steps

1. **Start System**
   - Follow Test 1 steps 1-6
   - Verify audio capture is working

2. **Initiate Shutdown**
   
   **Option A: UI Stop Button**:
   - Click "Stop Audio" button
   
   **Option B: Ctrl+C**:
   - Press Ctrl+C in terminal running uvicorn

3. **Observe Logs**
   
   **Expected Logs** (within 2 seconds):
   ```
   [AUDIO_ENGINE] Stopping...
   [TCP-MIC] Reader thread exiting (stop event set)
   [TCP-LOOPBACK] Reader thread exiting (stop event set)
   [AUDIO_ENGINE] TCP-Mic-Reader exited cleanly
   [AUDIO_ENGINE] TCP-Loopback-Reader exited cleanly
   [AUDIO_ENGINE] Engine process terminated
   [AUDIO_ENGINE] Stopped
   ```

4. **Measure Shutdown Time**
   ```powershell
   # Time the shutdown
   Measure-Command {
       # Click Stop Audio or press Ctrl+C
       # Wait for process to exit
   }
   ```
   
   **Expected**: < 2 seconds (typically 1-1.5 seconds)

5. **Check Process Exit**
   ```powershell
   # Verify no zombie processes
   Get-Process audio_engine
   ```
   
   **Expected**: Process not found (exit code 0)

### Success Criteria

✅ Shutdown completes within 2 seconds  
✅ Logs show "stop event set" as exit reason  
✅ Reader threads exit cleanly (not timeout warning)  
✅ Engine process terminated (not killed)  
✅ No zombie processes  

---

## Test 5: Long-Running Stability

**Goal**: Verify system runs for hours without manual intervention.

### Steps

1. **Start System**
   - Follow Test 1 steps 1-6
   - Verify audio capture is working

2. **Run Long-Term Test**
   ```powershell
   # Monitor status every 60 seconds for 1 hour
   for ($i=1; $i -le 60; $i++) {
       Write-Host "=== Check $i/60 ==="
       curl http://localhost:8000/audio/status
       Start-Sleep -Seconds 60
   }
   ```

3. **Speak Intermittently**
   - Every 5-10 minutes, speak into microphone for 30 seconds
   - Verify transcripts appear in UI

4. **Monitor Key Metrics**
   
   **During Speaking**:
   - `tcp_connected`: Should remain `true`
   - `bytes_received`: Should increase
   - `last_rx_age_ms`: Should be < 1000ms
   - `reconnect_count`: Should remain 0 (if stable)
   
   **During Silence**:
   - `tcp_connected`: Should remain `true`
   - `bytes_received`: Should still increase (background noise)
   - `last_rx_age_ms`: Should be < 100ms (continuous stream)
   - `reconnect_count`: Should remain 0

5. **Check Health Logs**
   
   **Expected Pattern** (every second):
   ```
   [HEALTH A] rx_age=0.05s enq_age=0.08s sent_age=0.10s q=1 drop=0 reconn=0
   [HEALTH B] rx_age=0.06s enq_age=0.09s sent_age=0.11s q=0 drop=0 reconn=0
   ```
   
   **Red Flags** (should NOT see):
   - ❌ `rx_age > 10.0s` (indicates TCP disconnect)
   - ❌ `reconn` increasing (indicates repeated disconnects)
   - ❌ `drop > 100` (indicates queue backpressure)

### Success Criteria

✅ System runs for 1+ hours without crashes  
✅ reconnect_count remains 0 (no disconnects)  
✅ bytes_received continuously increases  
✅ rx_age remains <1s when speaking  
✅ Transcripts appear consistently  
✅ No memory leaks (check task manager)  

---

## Test 6: Stress Test - Repeated Disconnects

**Goal**: Verify system handles repeated disconnects gracefully.

### Steps

1. **Start System**
   - Follow Test 1 steps 1-6
   - Verify audio capture is working

2. **Kill Engine Repeatedly**
   ```powershell
   # In a separate PowerShell window
   for ($i=1; $i -le 10; $i++) {
       Write-Host "=== Kill $i/10 ==="
       Start-Sleep -Seconds 30
       Get-Process audio_engine | Stop-Process -Force
       Start-Sleep -Seconds 5
       # Manually restart via UI or auto-restart if implemented
   }
   ```

3. **Monitor reconnect_count**
   ```powershell
   curl http://localhost:8000/audio/status | ConvertFrom-Json | Select-Object -ExpandProperty mic | Select-Object reconnect_count
   ```
   
   **Expected**: Increments by 1 after each kill/restart cycle

4. **Verify No Memory Leaks**
   - Check memory usage in Task Manager after each cycle
   - Should remain stable (~50-100MB)

5. **Verify No Thread Leaks**
   - Check thread count in Task Manager
   - Should remain stable (2 reader threads + main + uvicorn workers)

### Success Criteria

✅ System recovers after each disconnect  
✅ reconnect_count accurately tracks reconnections  
✅ No memory leaks (memory usage stable)  
✅ No thread leaks (thread count stable)  
✅ No zombie processes  

---

## Automated Test Script

```powershell
# test_reconnect.ps1
# Automated test for TCP reconnection fix

Write-Host "=== TCP Reconnection Test Suite ===" -ForegroundColor Cyan

# Test 1: Start backend
Write-Host "`n[Test 1] Starting backend..." -ForegroundColor Yellow
Start-Process python -ArgumentList "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000" -NoNewWindow
Start-Sleep -Seconds 3

# Test 2: Check initial status
Write-Host "`n[Test 2] Checking initial status..." -ForegroundColor Yellow
$status = Invoke-RestMethod -Uri "http://localhost:8000/audio/status"
if ($status.engine.running -eq $false) {
    Write-Host "  ✓ Engine not running (expected)" -ForegroundColor Green
} else {
    Write-Host "  ✗ Engine should not be running" -ForegroundColor Red
}

# Test 3: Start audio
Write-Host "`n[Test 3] Starting audio capture..." -ForegroundColor Yellow
$startResult = Invoke-RestMethod -Uri "http://localhost:8000/audio/start" -Method Post
if ($startResult.status -eq "started") {
    Write-Host "  ✓ Audio started successfully" -ForegroundColor Green
} else {
    Write-Host "  ✗ Failed to start audio: $($startResult.error)" -ForegroundColor Red
    exit 1
}

# Test 4: Check running status
Write-Host "`n[Test 4] Checking running status..." -ForegroundColor Yellow
Start-Sleep -Seconds 2
$status = Invoke-RestMethod -Uri "http://localhost:8000/audio/status"
if ($status.engine.running -eq $true -and $status.mic.tcp_connected -eq $true) {
    Write-Host "  ✓ Engine running and connected" -ForegroundColor Green
} else {
    Write-Host "  ✗ Engine not running or not connected" -ForegroundColor Red
}

# Test 5: Verify bytes increasing
Write-Host "`n[Test 5] Verifying bytes increasing..." -ForegroundColor Yellow
$bytes1 = $status.mic.bytes_received
Start-Sleep -Seconds 2
$status = Invoke-RestMethod -Uri "http://localhost:8000/audio/status"
$bytes2 = $status.mic.bytes_received
if ($bytes2 -gt $bytes1) {
    Write-Host "  ✓ Bytes increasing ($bytes1 -> $bytes2)" -ForegroundColor Green
} else {
    Write-Host "  ✗ Bytes not increasing" -ForegroundColor Red
}

# Test 6: Clean shutdown
Write-Host "`n[Test 6] Testing clean shutdown..." -ForegroundColor Yellow
$stopResult = Invoke-RestMethod -Uri "http://localhost:8000/audio/stop" -Method Post
if ($stopResult.status -eq "stopped") {
    Write-Host "  ✓ Audio stopped cleanly" -ForegroundColor Green
} else {
    Write-Host "  ✗ Failed to stop audio" -ForegroundColor Red
}

Write-Host "`n=== Test Suite Complete ===" -ForegroundColor Cyan
```

Run with:
```powershell
.\test_reconnect.ps1
```

---

## Troubleshooting

### Issue: Reconnection Not Working

**Symptoms**: Logs show reconnection attempts but never succeed

**Possible Causes**:
1. Engine process not running
2. Firewall blocking TCP ports 17711/17712
3. Engine listening on wrong IP (0.0.0.0 instead of 127.0.0.1)

**Solutions**:
```powershell
# Check engine process
Get-Process audio_engine

# Check port listeners
netstat -an | findstr "17711"
netstat -an | findstr "17712"

# Test manual connection
Test-NetConnection -ComputerName localhost -Port 17711
```

### Issue: Shutdown Takes Too Long

**Symptoms**: Shutdown takes > 5 seconds or reader threads timeout

**Possible Causes**:
1. Socket timeout too long (should be 1.0s)
2. Stop event not checked frequently enough
3. Blocking I/O in lock

**Solutions**:
- Verify socket timeout: `sock.settimeout(1.0)`
- Add stop event checks in all loops
- Move blocking operations outside locks

### Issue: Memory Leak

**Symptoms**: Memory usage increases over time

**Possible Causes**:
1. Sockets not closed properly
2. Thread references not cleared
3. Circular references preventing GC

**Solutions**:
- Verify socket.close() called in all error paths
- Clear thread references: `self._reader_threads = []`
- Use weak references if needed

### Issue: High CPU Usage

**Symptoms**: CPU usage > 50% for backend process

**Possible Causes**:
1. Tight reconnection loop without sleep
2. Too many log statements
3. Lock contention

**Solutions**:
- Add sleep in reconnection loop: `time.sleep(2.0)`
- Rate-limit logging to 1/sec
- Profile with cProfile to identify bottleneck

---

## Success Metrics Summary

After all tests pass, the system should demonstrate:

| Metric | Target | How to Measure |
|--------|--------|----------------|
| **Uptime** | 24+ hours | Run Test 5 overnight |
| **Reconnect Success Rate** | 100% | Run Test 6, check reconnect_count vs failures |
| **Recovery Time** | < 5 seconds | Measure time from disconnect to first transcript |
| **Shutdown Time** | < 2 seconds | Run Test 4, measure with stopwatch |
| **Memory Usage** | < 100MB | Task Manager during Test 5 |
| **CPU Usage** | < 5% idle, <20% active | Task Manager during normal operation |
| **Reconnect Count** | 0 (stable), <10/day | Check /audio/status over 24 hours |

---

## Reporting Issues

If any test fails, collect the following information:

1. **Logs**: Full console output from backend
2. **Status**: Output of `/audio/status` endpoint
3. **System Info**: Windows version, Python version, CPU/RAM
4. **Reproduction Steps**: Exact steps to reproduce the issue
5. **Expected vs Actual**: What you expected vs what happened

Submit to: [GitHub Issues](https://github.com/your-repo/issues) or email
