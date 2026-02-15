# Engine Crash/Restart Loop - Test Plan

## Prerequisites

1. **Rebuild the engine** with the new diagnostic logging:
   ```powershell
   cd engine
   mkdir build -ErrorAction SilentlyContinue
   cd build
   cmake ..
   cmake --build . --config Release
   ```
   This will create `engine/build/Release/audio_engine.exe`

2. Ensure backend dependencies are installed:
   ```powershell
   pip install -r requirements.txt
   ```

## Test Procedure

### Test 1: Normal Startup (60-second idle)

**Purpose**: Verify engine no longer crashes/restarts during idle operation

**Steps**:
1. Open a PowerShell terminal
2. Run the backend:
   ```powershell
   python backend/main.py
   ```
3. Open the web UI at `http://localhost:8000`
4. Click "Start Audio Capture"
5. Wait 60 seconds without talking or playing audio
6. Observe both backend console and engine output

**Expected Results**:
- ✅ Engine starts successfully and displays:
  ```
  [MAIN] Process ID: <pid>
  [MIC] === TCP server listening on 127.0.0.1:17711 ===
  [LOOPBACK] === TCP server listening on 127.0.0.1:17712 ===
  [MIC] === Client connected from 127.0.0.1 (connection #1) ===
  [LOOPBACK] === Client connected from 127.0.0.1 (connection #1) ===
  [MIC] === Audio capture started successfully ===
  [LOOPBACK] === Audio capture started successfully ===
  ```
- ✅ Backend displays:
  ```
  [AUDIO_ENGINE] Engine process started (PID: <pid>)
  [TCP-MIC] Connected to port 17711
  [TCP-LOOPBACK] Connected to port 17712
  ```
- ✅ Engine process stays alive (no restart messages)
- ✅ No WinError 10054 messages
- ✅ Backend status shows `restart_count: 0`

**Failure Indicators**:
- ❌ Engine process dies and displays exit code
- ❌ Backend shows `[ENGINE_SUPERVISOR] Engine process died...`
- ❌ `restart_count` increases
- ❌ Repeated TCP disconnection/reconnection messages

---

### Test 2: Graceful Shutdown (Ctrl+C)

**Purpose**: Verify clean shutdown without restart fights

**Steps**:
1. With engine running from Test 1 (or restart it)
2. Press `Ctrl+C` in the backend terminal
3. Observe shutdown sequence

**Expected Results**:
- ✅ Backend displays:
  ```
  [AUDIO_ENGINE] Stopping...
  [TCP-MIC] Reader thread exiting (stop event set)
  [TCP-LOOPBACK] Reader thread exiting (stop event set)
  [ENGINE_SUPERVISOR] Health monitor stopped
  [AUDIO_ENGINE] Engine process terminated
  [AUDIO_ENGINE] Stopped
  ```
- ✅ Engine displays:
  ```
  [MIC] === Capture thread EXITING (client disconnected) ===
  [LOOPBACK] === Capture thread EXITING (client disconnected) ===
  ```
- ✅ No restart attempts during shutdown
- ✅ Process exits cleanly within 3 seconds

**Failure Indicators**:
- ❌ `[ENGINE_SUPERVISOR] Attempting restart...` during shutdown
- ❌ Shutdown hangs or takes >5 seconds
- ❌ "WARNING: thread did not exit" messages

---

### Test 3: Diagnose Crash (if any occurs)

**Purpose**: Use new logging to identify crash cause

**If engine crashes during testing**:

1. **Check backend exit code output**:
   Look for:
   ```
   [ENGINE_SUPERVISOR] Engine process died with exit code: <code>
   ```

2. **Decode exit codes**:
   - `0xC0000005` / `-1073741819` = ACCESS_VIOLATION (null pointer/segfault)
   - `0xC0000135` / `-1073741515` = DLL_NOT_FOUND (missing dependency)
   - `0xC000013A` / `-1073741510` = CTRL+C received
   - Other non-zero = Application error exit

3. **Check engine stderr for detailed logs**:
   Look for `FATAL:` messages showing which initialization step failed:
   - COM initialization
   - Device enumerator creation
   - Default audio device detection
   - Audio client activation
   - Format negotiation
   - Capture client creation
   - TCP bind/listen/accept
   
4. **Check for WASAPI error codes**:
   - `0x80070490` = E_NOTFOUND (no audio device)
   - `0x88890008` = AUDCLNT_E_UNSUPPORTED_FORMAT
   - `0x88890017` = AUDCLNT_E_DEVICE_IN_USE
   - `10048` (WSA) = Port already in use
   - `10054` (WSA) = Connection reset by peer

---

## Success Criteria

✅ **Primary Goal**: Engine runs for 60+ seconds without crashing/restarting
✅ **Secondary Goal**: If crash occurs, logs clearly show the cause (exit code + detailed step)
✅ **Tertiary Goal**: Ctrl+C cleanly stops backend without restart loop

## Common Issues and Fixes

### Issue: Port Already in Use (WSAError 10048)
**Cause**: Previous engine process still holding port
**Fix**: 
```powershell
# Kill any running audio_engine.exe
taskkill /F /IM audio_engine.exe
# Wait 2 seconds for port cleanup
Start-Sleep -Seconds 2
```

### Issue: No Audio Device Found (0x80070490)
**Cause**: No microphone or speakers connected
**Fix**: Plug in audio device or enable default device in Windows Sound settings

### Issue: AUDCLNT_E_DEVICE_IN_USE (0x88890017)
**Cause**: Another application exclusively owns the audio device
**Fix**: Close other audio applications (Discord, Zoom, etc.)

---

## Next Steps After Testing

Once testing reveals the crash cause:
1. Update `ENGINE_CRASH_FIX_SUMMARY.md` with root cause
2. Implement targeted fix for that specific failure
3. Re-test with same procedure
