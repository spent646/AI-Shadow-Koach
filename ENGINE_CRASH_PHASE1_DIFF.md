# Phase 1: Backend Visibility Changes

## Summary
Modified `backend/audio_engine.py` to make engine crashes observable by inheriting console output and logging exit codes.

## Changes Made

### 1. Import sys module
```python
import sys
```

### 2. Initial engine start (lines 58-68)

**Before**:
```python
self.engine_process = subprocess.Popen(
    [str(engine_path)],
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE
)
```

**After**:
```python
# Start engine with console output inherited (for debugging crashes)
# stdout=None, stderr=None makes subprocess inherit parent's console
creation_flags = 0
if sys.platform == 'win32':
    creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP

self.engine_process = subprocess.Popen(
    [str(engine_path)],
    stdout=None,
    stderr=None,
    creationflags=creation_flags
)

print(f"[AUDIO_ENGINE] Engine process started (PID: {self.engine_process.pid})")
```

**Rationale**: 
- `stdout=None, stderr=None` allows engine output to flow to parent console
- `CREATE_NEW_PROCESS_GROUP` prevents Ctrl+C from propagating to engine (cleaner shutdown)
- PID logging helps identify which process to monitor

### 3. Stop event signaling (line 118)

**Before**:
```python
# Signal reader threads to stop
self._stop_event.set()
```

**After**:
```python
# Signal reader threads AND supervisor to stop (prevent restart during shutdown)
self._stop_event.set()
```

**Rationale**: Clarifies that stop event also prevents supervisor from restarting engine during shutdown

### 4. Engine restart with port cleanup delay (lines 250-277)

**Before**:
```python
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
```

**After**:
```python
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

# Wait for Windows port cleanup before restarting
print("[ENGINE_SUPERVISOR] Waiting 1.0s for port cleanup...")
time.sleep(1.0)

# Start new process
```

**Rationale**: Windows needs time to release TCP ports after process termination; 1 second delay prevents "address already in use" errors

### 5. Engine restart subprocess call (lines 272-289)

**Before**:
```python
new_proc = subprocess.Popen(
    [str(engine_path)],
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE
)

with self._lock:
    self.engine_process = new_proc
    self.engine_restart_count += 1

print(f"[ENGINE_SUPERVISOR] Engine restarted successfully (restart count: {self.engine_restart_count})")
```

**After**:
```python
# Start engine with console output inherited (for debugging crashes)
creation_flags = 0
if sys.platform == 'win32':
    creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP

new_proc = subprocess.Popen(
    [str(engine_path)],
    stdout=None,
    stderr=None,
    creationflags=creation_flags
)

with self._lock:
    self.engine_process = new_proc
    self.engine_restart_count += 1

print(f"[ENGINE_SUPERVISOR] Engine restarted successfully (PID: {new_proc.pid}, restart count: {self.engine_restart_count})")
```

**Rationale**: Same as initial start - inherit console output and log PID

### 6. Engine health monitor with exit code logging (lines 293-330)

**Before**:
```python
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
```

**After**:
```python
while not self._stop_event.is_set():
    if not self._is_engine_alive():
        # Log exit code to diagnose crash
        with self._lock:
            proc = self.engine_process
        
        if proc:
            exit_code = proc.poll()
            print(f"[ENGINE_SUPERVISOR] Engine process died with exit code: {exit_code}")
            
            # Decode common Windows crash codes
            if exit_code is not None:
                if exit_code < 0:
                    # Negative exit codes on Windows are typically signals
                    print(f"[ENGINE_SUPERVISOR] Exit code indicates signal/crash (code: {exit_code})")
                elif exit_code == 0xC0000005 or exit_code == -1073741819:
                    print("[ENGINE_SUPERVISOR] Exit code 0xC0000005 = ACCESS_VIOLATION (segfault/null pointer)")
                elif exit_code == 0xC0000135 or exit_code == -1073741515:
                    print("[ENGINE_SUPERVISOR] Exit code 0xC0000135 = DLL_NOT_FOUND (missing dependency)")
                elif exit_code == 0xC000013A or exit_code == -1073741510:
                    print("[ENGINE_SUPERVISOR] Exit code 0xC000013A = CTRL+C received")
                elif exit_code > 0:
                    print(f"[ENGINE_SUPERVISOR] Exit code {exit_code} indicates error exit")
        
        # Only restart if not shutting down
        if not self._stop_event.is_set():
            print("[ENGINE_SUPERVISOR] Attempting restart...")
            if self._restart_engine():
                # Engine restarted, sockets will reconnect automatically
                # Mark sockets as disconnected to trigger reconnection
                with self._lock:
                    self.mic_socket = None
                    self.loopback_socket = None
                    self.mic_connected = False
                    self.loopback_connected = False
        else:
            print("[ENGINE_SUPERVISOR] Shutdown in progress, skipping restart")
    
    # Check every 2 seconds
    time.sleep(2.0)
```

**Rationale**: 
- Captures and logs exit code for crash diagnosis
- Decodes common Windows crash codes (access violation, missing DLL, etc.)
- Explicitly checks stop event before restarting to avoid shutdown fight
- Logs when restart is skipped due to shutdown

## Impact

### Before
- Engine crashes were invisible (stdout/stderr piped but never read)
- No exit code information
- Supervisor could restart during shutdown (race condition)
- Windows port reuse errors possible on quick restarts

### After
- ✅ Engine output visible in real-time on console
- ✅ Exit codes logged and decoded (identifies ACCESS_VIOLATION, DLL_NOT_FOUND, etc.)
- ✅ Supervisor respects shutdown and won't restart
- ✅ 1-second delay prevents port reuse errors
- ✅ PID tracking for process monitoring

## Testing
See `ENGINE_CRASH_TEST_PLAN.md` for verification procedures.
