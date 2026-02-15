# Engine Supervision & Recovery - Test Plan

## Prerequisites

- Windows 10/11
- Python 3.8+
- CMake 3.10+
- MSVC or MinGW compiler
- Microphone connected

## Build Updated Engine

```powershell
cd engine/build
cmake ..
cmake --build . --config Release
cd ../..

# Verify executable exists
Test-Path engine/build/Release/audio_engine.exe
```

---

## Test 1: Normal Operation (5 Minutes)

**Goal**: Verify system runs continuously with reduced log spam.

### Steps

1. Start backend:
```powershell
python -m uvicorn backend.main:app --reload
```

2. Open browser to http://localhost:8000

3. Click "Start Audio"

4. Speak intermittently for 5 minutes

5. Monitor logs

### Expected Logs

```
[TCP-MIC] Reader thread started
[TCP-LOOPBACK] Reader thread started
[ENGINE_SUPERVISOR] Health monitor started
[HEALTH A] rx_age=0.05s enq_age=0.08s sent_age=0.10s q=1 drop=0 reconn=0
[HEALTH B] rx_age=0.06s enq_age=0.09s sent_age=0.11s q=0 drop=0 reconn=0
... (one log every 5 seconds per stream)
```

### Success Criteria

✅ Transcripts appear continuously  
✅ Health logs appear every 5 seconds (not more frequently)  
✅ No disconnects or reconnects  
✅ No errors or warnings  
✅ `rx_age` < 1.0s when speaking  

### Failure Indicators

❌ Health logs appearing every 1 second (log spam not fixed)  
❌ Transcripts stop appearing (capture failure)  
❌ `rx_age` > 10.0s (TCP stream dead)  
❌ Error messages in logs  

---

## Test 2: Engine Process Kill Recovery

**Goal**: Verify automatic recovery when engine crashes.

### Steps

1. Start audio capture (Test 1 steps 1-3)

2. Verify transcription working (speak a sentence)

3. Kill engine process:
```powershell
Get-Process audio_engine | Stop-Process -Force
```

4. Observe logs for automatic recovery

5. Wait 5 seconds

6. Speak again, verify transcription resumes

7. Check status endpoint:
```powershell
curl http://localhost:8000/audio/status | ConvertFrom-Json | Select-Object -ExpandProperty engine
```

### Expected Logs

```
[TCP-MIC] Connection error (ConnectionResetError): [WinError 10054] ... Will attempt reconnect.
[TCP-LOOPBACK] Connection error (ConnectionResetError): [WinError 10054] ... Will attempt reconnect.
[TCP-MIC] Socket disconnected, attempting reconnect...
[TCP-LOOPBACK] Socket disconnected, attempting reconnect...
[ENGINE_SUPERVISOR] Engine process died, attempting restart...
[ENGINE_SUPERVISOR] Engine restarted successfully (restart count: 1)
[TCP-MIC] Connected to port 17711
[TCP-MIC] Reconnected successfully (total reconnects: 1)
[TCP-LOOPBACK] Connected to port 17712
[TCP-LOOPBACK] Reconnected successfully (total reconnects: 1)
```

### Expected Status Response

```json
{
  "running": true,
  "restart_count": 1
}
```

### Success Criteria

✅ Engine restarts automatically within 3-4 seconds  
✅ TCP sockets reconnect automatically  
✅ Transcription resumes without manual intervention  
✅ `restart_count` increments to 1  
✅ No errors after recovery  

### Timing

- T+0.0s: Kill engine
- T+0.1s: TCP disconnect detected
- T+2.0s: Health monitor detects death, restarts engine
- T+3.0s: Engine running, TCP server listening
- T+3.5s: Sockets reconnected
- T+3.6s: Transcription resumes

**Total recovery: 3-4 seconds**

### Failure Indicators

❌ Engine doesn't restart (stuck)  
❌ TCP reconnect fails (connection refused)  
❌ Transcription doesn't resume (audio pipeline broken)  
❌ Recovery takes > 10 seconds  

---

## Test 3: TCP Reconnect Escalation

**Goal**: Verify escalation to engine restart when TCP reconnect fails repeatedly.

### Steps

1. Start audio capture

2. Manually block TCP ports:
```powershell
# Create firewall rule to block localhost connections
New-NetFirewallRule -DisplayName "Block-Audio-Engine" -Direction Outbound -LocalPort 17711,17712 -Protocol TCP -Action Block
```

3. Wait for TCP disconnect (may need to restart audio)

4. Observe reconnect attempts for 10+ seconds

5. Observe escalation to engine restart

6. Remove firewall rule:
```powershell
Remove-NetFirewallRule -DisplayName "Block-Audio-Engine"
```

7. Verify recovery

### Expected Logs

```
[TCP-MIC] Socket disconnected, attempting reconnect...
[TCP-MIC] Connection attempt 1/3 failed: [WinError 10061] ... Retry in 0.5s
[TCP-MIC] Connection attempt 2/3 failed: [WinError 10061] ... Retry in 1.0s
[TCP-MIC] Connection attempt 3/3 failed: [WinError 10061] ... Retry in 2.0s
... (retries continue) ...
[TCP-MIC] Failed to reconnect for 10.1s, triggering engine restart...
[TCP-MIC] Engine appears alive but not accepting connections, restarting...
[ENGINE_SUPERVISOR] Restarting engine process...
[ENGINE_SUPERVISOR] Engine restarted successfully (restart count: 1)
[TCP-MIC] Reconnected successfully (total reconnects: 1)
```

### Success Criteria

✅ Reconnect attempts logged for 10+ seconds  
✅ Escalation triggered after 10s threshold  
✅ Engine restarted even though process was alive  
✅ After firewall removal, reconnect succeeds  

---

## Test 4: Microphone Unplug/Replug

**Goal**: Verify recovery when audio device is removed and re-added.

### Steps

1. Start audio capture

2. Speak, verify transcription working

3. Physically unplug microphone

4. Observe logs

5. Wait 5 seconds

6. Replug microphone

7. Speak, verify transcription resumes

### Expected Logs (After Unplug)

```
[MIC] GetBuffer failed: 0x88890004
[MIC] WASAPI capture error, exiting thread but TCP server remains active
[MIC] Audio capture stopped
[MIC] Client disconnected, send() failed with error: 10054 (WSAError)
[TCP-MIC] Socket closed by peer (0 bytes received). Will attempt reconnect.
[MIC] Waiting for client connection...
[TCP-MIC] Socket disconnected, attempting reconnect...
[TCP-MIC] Connected to port 17711
[TCP-MIC] Reconnected successfully (total reconnects: 1)
[MIC] Client connected from 127.0.0.1
[MIC] Device format: 48000Hz, 1 channels, 16 bits
[MIC] Audio capture started successfully
```

### Expected Logs (After Replug)

```
[MIC] Device format: 48000Hz, 1 channels, 16 bits
[MIC] Audio capture started successfully
[MIC] Sent 19200 bytes
```

### Success Criteria

✅ Engine remains running (no restart needed)  
✅ TCP server continues accepting connections  
✅ After replug, capture resumes within 1 second  
✅ Transcription resumes automatically  
✅ No manual intervention required  

### Key Insight

**Engine does NOT need to restart for mic unplug.** Only the capture thread exits and respawns. TCP server remains active.

---

## Test 5: Clean Shutdown

**Goal**: Verify all threads exit cleanly within 2 seconds.

### Steps

1. Start audio capture

2. Verify working

3. Press Ctrl+C (or click "Stop Audio")

4. Measure shutdown time (use stopwatch)

5. Verify no zombie processes

### Expected Logs

```
[AUDIO_ENGINE] Stopping...
[ENGINE_SUPERVISOR] Health monitor stopped
[TCP-MIC] Reader thread exiting (stop event set)
[TCP-LOOPBACK] Reader thread exiting (stop event set)
[AUDIO_ENGINE] Engine-Monitor exited cleanly
[AUDIO_ENGINE] TCP-Mic-Reader exited cleanly
[AUDIO_ENGINE] TCP-Loopback-Reader exited cleanly
[AUDIO_ENGINE] Engine process terminated
[AUDIO_ENGINE] Stopped
```

### Verify No Zombie Processes

```powershell
Get-Process audio_engine
# Should return: "Get-Process : Cannot find a process with the name 'audio_engine'"
```

### Success Criteria

✅ Shutdown completes within 2 seconds  
✅ All threads exit cleanly (no timeout warnings)  
✅ Engine process terminated (not killed)  
✅ No zombie processes  
✅ No errors during shutdown  

### Failure Indicators

❌ Shutdown takes > 5 seconds  
❌ Timeout warnings (threads didn't exit)  
❌ Engine process killed (not terminated gracefully)  
❌ Zombie processes remain  

---

## Test 6: Restart Storm Prevention

**Goal**: Verify restart throttling prevents infinite restart loops.

### Setup

Simulate a crashing engine by modifying the engine code:

```cpp
// In engine/src/main.cpp, main() function:
int main() {
    std::cout << "Crashing immediately for test..." << std::endl;
    return 1;  // Exit immediately
}
```

Rebuild engine:
```powershell
cd engine/build
cmake --build . --config Release
```

### Steps

1. Start backend

2. Click "Start Audio"

3. Observe logs for restart attempts

4. Count restarts over 30 seconds

5. Verify throttling is working

### Expected Logs

```
[ENGINE_SUPERVISOR] Engine process died, attempting restart...
[ENGINE_SUPERVISOR] Engine restarted successfully (restart count: 1)
[ENGINE_SUPERVISOR] Engine process died, attempting restart...
[ENGINE_SUPERVISOR] Restart throttled (last restart was < 5s ago)
... (wait 5 seconds) ...
[ENGINE_SUPERVISOR] Engine process died, attempting restart...
[ENGINE_SUPERVISOR] Engine restarted successfully (restart count: 2)
```

### Expected Restart Rate

Maximum: 1 restart per 5 seconds = 6 restarts per 30 seconds

### Success Criteria

✅ Restarts are throttled to max 1 per 5 seconds  
✅ System doesn't hang or freeze  
✅ CPU usage remains reasonable (<50%)  
✅ Memory usage remains stable  

### Cleanup

Restore original engine code:
```powershell
git checkout engine/src/main.cpp
cd engine/build
cmake --build . --config Release
```

---

## Performance Benchmarks

### Log Volume

**Before**: 
- 1 health log per second per stream
- 2 streams × 60 seconds = 120 lines/minute

**After**:
- 1 health log per 5 seconds per stream  
- 2 streams × 12 logs/min = 24 lines/minute

**Reduction**: 80% less log spam

### Recovery Times

| Scenario | Target | Acceptable Range |
|----------|--------|------------------|
| Engine crash | 3-4s | 2-5s |
| TCP disconnect (engine alive) | 1-10s | 0.5-15s |
| Mic unplug/replug | <1s after replug | 0.5-2s |
| Clean shutdown | <2s | 1-3s |

### Resource Usage

| Metric | Target | Max Acceptable |
|--------|--------|----------------|
| CPU (idle) | <5% | <10% |
| CPU (active transcription) | <20% | <40% |
| Memory | <100MB | <200MB |
| Thread count | 5-7 | <10 |

---

## Automated Test Script

```powershell
# test_engine_supervision.ps1
# Automated test suite for engine supervision

Write-Host "=== Engine Supervision Test Suite ===" -ForegroundColor Cyan

# Test 1: Build engine
Write-Host "`n[Test 1] Building updated engine..." -ForegroundColor Yellow
cd engine/build
cmake ..
$buildResult = cmake --build . --config Release 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "  ✗ Build failed" -ForegroundColor Red
    exit 1
}
Write-Host "  ✓ Engine built successfully" -ForegroundColor Green
cd ../..

# Test 2: Start backend
Write-Host "`n[Test 2] Starting backend..." -ForegroundColor Yellow
$backendJob = Start-Job -ScriptBlock {
    python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
}
Start-Sleep -Seconds 5
Write-Host "  ✓ Backend started" -ForegroundColor Green

# Test 3: Start audio
Write-Host "`n[Test 3] Starting audio capture..." -ForegroundColor Yellow
try {
    $startResult = Invoke-RestMethod -Uri "http://localhost:8000/audio/start" -Method Post
    if ($startResult.status -eq "started") {
        Write-Host "  ✓ Audio started successfully" -ForegroundColor Green
    } else {
        Write-Host "  ✗ Failed to start audio: $($startResult.error)" -ForegroundColor Red
        Stop-Job $backendJob
        exit 1
    }
} catch {
    Write-Host "  ✗ Failed to connect to backend: $_" -ForegroundColor Red
    Stop-Job $backendJob
    exit 1
}

# Test 4: Verify engine running
Write-Host "`n[Test 4] Checking engine status..." -ForegroundColor Yellow
$status = Invoke-RestMethod -Uri "http://localhost:8000/audio/status"
if ($status.engine.running -eq $true) {
    Write-Host "  ✓ Engine running" -ForegroundColor Green
} else {
    Write-Host "  ✗ Engine not running" -ForegroundColor Red
}

# Test 5: Kill engine and verify restart
Write-Host "`n[Test 5] Testing engine restart..." -ForegroundColor Yellow
$engineProc = Get-Process audio_engine -ErrorAction SilentlyContinue
if ($engineProc) {
    Stop-Process -Id $engineProc.Id -Force
    Write-Host "  ✓ Engine process killed" -ForegroundColor Yellow
    
    # Wait for restart
    Start-Sleep -Seconds 5
    
    $status = Invoke-RestMethod -Uri "http://localhost:8000/audio/status"
    if ($status.engine.restart_count -gt 0) {
        Write-Host "  ✓ Engine restarted automatically (restart_count: $($status.engine.restart_count))" -ForegroundColor Green
    } else {
        Write-Host "  ✗ Engine did not restart" -ForegroundColor Red
    }
} else {
    Write-Host "  ⚠ Engine process not found" -ForegroundColor Yellow
}

# Test 6: Clean shutdown
Write-Host "`n[Test 6] Testing clean shutdown..." -ForegroundColor Yellow
$stopResult = Invoke-RestMethod -Uri "http://localhost:8000/audio/stop" -Method Post
if ($stopResult.status -eq "stopped") {
    Write-Host "  ✓ Audio stopped cleanly" -ForegroundColor Green
} else {
    Write-Host "  ✗ Failed to stop audio" -ForegroundColor Red
}

# Cleanup
Stop-Job $backendJob
Remove-Job $backendJob

Write-Host "`n=== Test Suite Complete ===" -ForegroundColor Cyan
Write-Host "Manually verify:" -ForegroundColor Yellow
Write-Host "  - No zombie processes (Get-Process audio_engine should fail)" -ForegroundColor Yellow
Write-Host "  - Check full logs for errors" -ForegroundColor Yellow
```

Run with:
```powershell
.\test_engine_supervision.ps1
```

---

## Success Checklist

After running all tests, verify:

- [ ] Test 1: Normal operation for 5+ minutes
- [ ] Test 2: Engine kill recovers automatically within 5s
- [ ] Test 3: TCP reconnect escalates to engine restart after 10s
- [ ] Test 4: Mic unplug/replug recovers within 1s
- [ ] Test 5: Clean shutdown within 2 seconds
- [ ] Test 6: Restart throttling prevents storms
- [ ] Health logs appear every 5 seconds (not more)
- [ ] No memory leaks (memory usage stable)
- [ ] No zombie processes after shutdown
- [ ] Status endpoint shows accurate restart_count
