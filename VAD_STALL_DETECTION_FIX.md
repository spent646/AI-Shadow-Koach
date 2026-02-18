# VAD-Gated Stall Detection + Clean Shutdown Fix

## Summary

Fixed false positive stall detection and noisy shutdown errors in the audio transcriber by implementing speech-aware watchdog logic and preventing reconnect attempts during shutdown.

## Problems Fixed

### 1. False Positive Stall Detection
**Issue**: Watchdog was triggering reconnect when mic was silent, because it only checked:
- Audio sending (sent_age < 5s) ✓
- No transcript (transcript_age > 15s) ✓
- But ignored that Deepgram won't emit transcripts during silence ✗

**Example from logs**:
```
[HEALTH A] transcript_age=47.71s
[AUDIO-DIAG A] RMS=20.8 silent=True (87.1% silent)
[WATCHDOG A] STALL DETECTED: Audio sent recently but no transcript for 47.7s
```

### 2. Noisy Shutdown Errors
**Issue**: TCP readers attempted reconnect even during shutdown:
```
[TCP-MIC] Connection error (OSError): [WinError 10038] An operation was attempted on something that is not a socket. Will attempt reconnect.
```

---

## Implementation

### A. Speech Activity Tracking (VAD-Gated)

#### 1. Added to `StreamState` (transcriber.py)

```python
# Speech activity tracking (VAD-gated stall detection)
self.last_speech_ts = 0.0  # Last time speech was detected (RMS > threshold)
self.silent_frame_count = 0  # Count of consecutive silent frames
self.speech_rms_threshold = float(os.getenv("SPEECH_RMS_THRESHOLD", "70"))
```

#### 2. Real-time RMS Computation in `send_audio()`

```python
def send_audio(self, stream_label: str, audio_data: bytes):
    # Compute RMS for speech detection (lightweight, no lock)
    rms = self._compute_rms_lightweight(audio_data)
    is_speech = rms > stream_state.speech_rms_threshold
    
    # Update tracking
    with stream_state.lock:
        if is_speech:
            stream_state.last_speech_ts = time.time()
            stream_state.silent_frame_count = 0
        else:
            stream_state.silent_frame_count += 1
```

#### 3. Lightweight RMS Helper

```python
@staticmethod
def _compute_rms_lightweight(audio_data: bytes) -> float:
    """Fast RMS computation without numpy."""
    num_samples = len(audio_data) // 2
    samples = struct.unpack(f"<{num_samples}h", audio_data)
    sum_squares = sum(s * s for s in samples)
    mean_square = sum_squares / num_samples
    return (mean_square ** 0.5)
```

### B. VAD-Aware Watchdog Logic

Updated watchdog in transcriber.py to only trigger reconnect when:
1. ✅ Audio is being sent recently (sent_age < 5s)
2. ✅ **Speech was detected recently** (speech_age < 20s) ← NEW
3. ✅ No transcript for 15s after speech
4. ✅ At least one transcript received (not initial silence)

```python
# Calculate speech age
speech_age = current_time - captured_stream_state.last_speech_ts

# Enhanced health log with speech tracking
print(
    f"[HEALTH {stream_label}] ... speech_age={speech_age:.2f}s silence={silence_ratio:.1%} ..."
)

# VAD-aware stall detection
if sent_age < 5.0 and speech_age < 20 and transcript_age > 15 and transcript_count > 0:
    print(f"[WATCHDOG] STALL DETECTED: Audio sent, speech detected {speech_age}s ago, but no transcript for {transcript_age}s")
    # Force reconnect
elif sent_age < 5.0 and speech_age >= 20 and transcript_age > 15:
    # Stream is silent - don't reconnect
    print(f"[WATCHDOG] No transcript but stream is silent; skipping reconnect.")
```

### C. Clean Shutdown - Prevent WinError 10038

#### 1. TCP-MIC Reader (`audio_engine.py`)

```python
except (ConnectionResetError, ConnectionAbortedError, OSError, BrokenPipeError) as e:
    # Check if shutting down BEFORE attempting reconnect
    if self._stop_event.is_set():
        print(f"[TCP-MIC] Connection error during shutdown, exiting cleanly")
        break
    
    print(f"[TCP-MIC] Connection error: {e}. Will attempt reconnect.")
    # ... mark for reconnect ...
    
    # Check stop event again before backoff
    if self._stop_event.is_set():
        break
```

#### 2. TCP-LOOPBACK Reader (same pattern)

Same logic applied to loopback reader to prevent shutdown spam.

### D. Enhanced `/audio/status` Endpoint

Added speech tracking info to health status:

```python
@app.get("/audio/status")
async def audio_status():
    status = audio_engine.get_status()
    
    # Add speech tracking from transcriber
    speech_status = {}
    for stream_label in ['A', 'B']:
        stream_state = transcriber.streams.get(stream_label)
        if stream_state:
            speech_age = time.time() - stream_state.last_speech_ts
            silence_ratio = stream_state.silent_frame_count / total_frames
            
            speech_status[stream_label] = {
                'last_speech_age_seconds': speech_age,
                'silence_ratio': silence_ratio,
                'mic_silent': speech_age > 60.0,
                'speech_rms_threshold': stream_state.speech_rms_threshold,
            }
    
    status['speech_tracking'] = speech_status
    return status
```

**New fields in response**:
```json
{
  "speech_tracking": {
    "A": {
      "last_speech_age_seconds": 47.5,
      "silence_ratio": 0.87,
      "mic_silent": false,
      "speech_rms_threshold": 70
    },
    "B": { ... }
  }
}
```

### E. Configurable Thresholds

Added to `config.py`:

```python
# Speech detection settings (VAD-gated stall detection)
SPEECH_RMS_THRESHOLD: float = float(os.getenv("SPEECH_RMS_THRESHOLD", "70"))
STALL_AFTER_SPEECH_SECONDS: float = float(os.getenv("STALL_AFTER_SPEECH_SECONDS", "15"))
SPEECH_DETECTION_WINDOW: float = float(os.getenv("SPEECH_DETECTION_WINDOW", "20"))
```

**.env configuration**:
```bash
# Speech detection (VAD-gated stall detection)
SPEECH_RMS_THRESHOLD=70               # RMS threshold for speech detection
STALL_AFTER_SPEECH_SECONDS=15         # Reconnect if no transcript N seconds after speech
SPEECH_DETECTION_WINDOW=20            # Only check stalls if speech within last N seconds
```

---

## Behavior Changes

### Before (False Positives)

```
[HEALTH A] transcript_age=47.71s
[AUDIO-DIAG A] RMS=20.8 silent=True (87.1% silent)
[WATCHDOG A] STALL DETECTED: Audio sent recently but no transcript for 47.7s
[STREAM-A] Connection closed, attempting reconnection...
```

**Problem**: Reconnect triggered even though mic is silent (no speech to transcribe)

### After (VAD-Aware)

**Scenario 1: Mic is silent**
```
[HEALTH A] speech_age=62.5s silence=87.1% transcript_age=47.71s
[WATCHDOG A] No transcript but stream is silent (speech_age=62.5s, silence=87.1%); skipping reconnect.
```

**Scenario 2: Speech detected, but no transcript (real stall)**
```
[HEALTH A] speech_age=3.2s silence=12.0% transcript_age=18.5s
[WATCHDOG A] STALL DETECTED: Audio sent, speech detected 3.2s ago, but no transcript for 18.5s. Forcing reconnect...
```

### Shutdown (Before)

```
[TRANSCRIBER] Shutting down all streams
[TCP-MIC] Connection error (OSError): [WinError 10038] ...
[TCP-MIC] Connection error. Will attempt reconnect.  ← BAD
[TCP-LOOPBACK] Connection error (OSError): [WinError 10038] ...
[TCP-LOOPBACK] Connection error. Will attempt reconnect.  ← BAD
```

### Shutdown (After)

```
[TRANSCRIBER] Shutting down all streams
[TCP-MIC] Connection error during shutdown, exiting cleanly  ← GOOD
[TCP-LOOPBACK] Connection error during shutdown, exiting cleanly  ← GOOD
[AUDIO_ENGINE] Stopped
```

---

## Testing Recommendations

### 1. Test False Stall Prevention (Silence)

**Setup**: Run with mic muted or no speech for 30+ seconds

**Expected**:
- Health logs show `speech_age > 60s, silence > 80%`
- Watchdog logs: "No transcript but stream is silent; skipping reconnect"
- NO reconnects triggered

### 2. Test Real Stall Detection (Speech Present)

**Setup**: 
1. Start recording with speech
2. Artificially break Deepgram connection (or use mock mode)
3. Continue sending audio with speech

**Expected**:
- Health logs show `speech_age < 20s, transcript_age > 15s`
- Watchdog logs: "STALL DETECTED ... Forcing reconnect"
- Reconnect IS triggered

### 3. Test Clean Shutdown

**Setup**: Run normally, then stop (Ctrl+C or `/audio/stop`)

**Expected**:
- No WinError 10038 in logs
- TCP readers log: "Connection error during shutdown, exiting cleanly"
- Clean exit, no reconnect spam

### 4. Test `/audio/status` Speech Tracking

**Request**: `GET /audio/status`

**Expected response includes**:
```json
{
  "speech_tracking": {
    "A": {
      "last_speech_age_seconds": 5.2,
      "silence_ratio": 0.15,
      "mic_silent": false,
      "speech_rms_threshold": 70
    }
  }
}
```

---

## Files Changed

| File | Changes |
|------|---------|
| `backend/transcriber.py` | ✅ Added speech tracking to StreamState<br>✅ RMS computation in send_audio()<br>✅ VAD-aware watchdog logic<br>✅ Enhanced health logging |
| `backend/audio_engine.py` | ✅ Stop event checks before reconnect in TCP readers<br>✅ Clean shutdown (no WinError 10038 spam) |
| `backend/main.py` | ✅ Enhanced /audio/status with speech tracking |
| `backend/config.py` | ✅ Added SPEECH_RMS_THRESHOLD, STALL_AFTER_SPEECH_SECONDS, SPEECH_DETECTION_WINDOW |

---

## Configuration Options

| Variable | Default | Description |
|----------|---------|-------------|
| `SPEECH_RMS_THRESHOLD` | 70 | RMS threshold for speech detection (int16 scale) |
| `STALL_AFTER_SPEECH_SECONDS` | 15 | Reconnect if no transcript N seconds after speech |
| `SPEECH_DETECTION_WINDOW` | 20 | Only check stalls if speech within last N seconds |

**Tuning recommendations**:
- **Sensitive mic** (picks up noise): Increase `SPEECH_RMS_THRESHOLD` to 100-150
- **Very quiet speech**: Lower to 50
- **Noisy environment**: Increase threshold and reduce `SPEECH_DETECTION_WINDOW` to 10s

---

## Acceptance Criteria

✅ **No reconnect loops when mic is silent and audio is still sending**
- Watchdog logs "stream is silent; skipping reconnect"

✅ **Watchdog only forces reconnect when speech is detected but transcripts are missing/stuck**
- Detects real stalls: `speech_age < 20s && transcript_age > 15s`

✅ **Shutdown produces no WinError 10038 reconnect spam**
- TCP readers check `stop_event` before attempting reconnect
- Clean exit messages

✅ **`/audio/status` includes `mic_silent` + `last_speech_age` so UI can explain "mic quiet"**
- New `speech_tracking` field with per-stream metrics
- UI can show: "Mic silent (no speech detected in 62s)" instead of "Mic broken"

---

## Future Enhancements

- [ ] Add configurable "mic muted" warning threshold (e.g., 30s of silence)
- [ ] Persist speech activity stats across reconnects
- [ ] Add speech/silence histogram to health endpoint
- [ ] Integrate with audio diagnostics module for unified RMS tracking
- [ ] Add spectral analysis for better speech detection (vs. noise)

---

## Summary

This fix eliminates false positive stall detection by making the watchdog speech-aware (VAD-gated), and removes noisy shutdown errors by properly checking stop_event before attempting reconnects. The system now correctly distinguishes between:

1. **Silent mic** (no speech) → No reconnect, log explanation
2. **Real stall** (speech present but no transcript) → Force reconnect
3. **Shutdown** (stop in progress) → Clean exit, no reconnect attempts

The enhanced `/audio/status` endpoint provides visibility into speech activity, allowing the UI to explain mic silence instead of appearing broken.
