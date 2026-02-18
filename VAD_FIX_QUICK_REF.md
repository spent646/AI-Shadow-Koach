# VAD Stall Detection + Clean Shutdown - Quick Reference

## What Was Fixed

### Problem 1: False Stall Detection During Silence
- **Before**: Watchdog reconnects when mic is silent (no transcripts because no speech)
- **After**: Watchdog only reconnects if speech was detected but transcripts are missing

### Problem 2: Shutdown WinError 10038 Spam
- **Before**: TCP readers try to reconnect during shutdown
- **After**: TCP readers check stop_event and exit cleanly

## Key Changes

### 1. Speech Activity Tracking (transcriber.py)
```python
# New fields in StreamState
self.last_speech_ts = 0.0  # Tracks when speech was last detected
self.silent_frame_count = 0  # Counts silent frames
self.speech_rms_threshold = 70  # Configurable via SPEECH_RMS_THRESHOLD
```

### 2. Real-time RMS in send_audio()
- Computes lightweight RMS for each audio frame
- Updates last_speech_ts when RMS > threshold
- No blocking or expensive operations

### 3. VAD-Aware Watchdog
```python
# Only reconnect if:
if sent_age < 5 and speech_age < 20 and transcript_age > 15:
    # Real stall - force reconnect
elif sent_age < 5 and speech_age >= 20:
    # Stream is silent - skip reconnect
    log("No transcript but stream is silent; skipping reconnect")
```

### 4. Clean Shutdown (audio_engine.py)
```python
except (ConnectionError, OSError) as e:
    if self._stop_event.is_set():
        print("Connection error during shutdown, exiting cleanly")
        break  # Don't attempt reconnect
```

### 5. Enhanced Health Status (main.py)
```python
GET /audio/status
{
  "speech_tracking": {
    "A": {
      "last_speech_age_seconds": 47.5,
      "silence_ratio": 0.87,
      "mic_silent": false
    }
  }
}
```

## Environment Variables

```bash
# Speech detection thresholds
SPEECH_RMS_THRESHOLD=70               # RMS threshold for speech (default: 70)
STALL_AFTER_SPEECH_SECONDS=15         # Reconnect if no transcript N sec after speech
SPEECH_DETECTION_WINDOW=20            # Only check stalls if speech in last N sec
```

## Testing

### Test 1: Silent Mic (No False Reconnects)
1. Start with mic muted or no speech for 30+ seconds
2. Check logs: Should see "No transcript but stream is silent; skipping reconnect"
3. No reconnections should occur

### Test 2: Real Stall (Reconnects Properly)
1. Start with active speech
2. Break Deepgram connection (mock mode or network issue)
3. Check logs: Should see "STALL DETECTED ... Forcing reconnect"
4. Reconnection should occur

### Test 3: Clean Shutdown (No WinError Spam)
1. Run normally, then stop (Ctrl+C or /audio/stop)
2. Check logs: Should see "Connection error during shutdown, exiting cleanly"
3. No WinError 10038 messages

### Test 4: Health Endpoint
```bash
curl http://localhost:8000/audio/status
```
Should include `speech_tracking` with `last_speech_age_seconds` and `silence_ratio`

## Files Modified

- `backend/transcriber.py` - Speech tracking + VAD watchdog
- `backend/audio_engine.py` - Clean shutdown logic
- `backend/main.py` - Enhanced /audio/status
- `backend/config.py` - New env vars

## Quick Start

No changes needed to existing workflows. The system automatically:
- Tracks speech activity in real-time
- Uses speech-aware stall detection
- Handles shutdown cleanly

**Optional tuning**: Adjust `SPEECH_RMS_THRESHOLD` in `.env` if false positives/negatives occur.

## Success Criteria

✅ No reconnects during mic silence  
✅ Reconnects only when speech present but no transcripts  
✅ Clean shutdown with no WinError 10038  
✅ `/audio/status` shows speech tracking data
