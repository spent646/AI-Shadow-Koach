# Quick Verification Steps - Deepgram Stall Fix

## Start the System
```powershell
# Terminal 1: Start backend
.\launch.ps1
# OR
python -m backend.main
```

## Expected Startup Logs
```
[TRANSCRIBER] Faulthandler enabled: thread dumps every 30s
[AUDIO_ENGINE] Engine process started (PID: 12345)
[STREAM-A][W-abcd1234] Stream state created (bounded queue maxsize=150)
[STREAM-B][W-efgh5678] Stream state created (bounded queue maxsize=150)
[STREAM-A][W-abcd1234] === Worker thread STARTED (single instance guaranteed) ===
[STREAM-B][W-efgh5678] === Worker thread STARTED (single instance guaranteed) ===
```

## During Normal Operation (Every 5 seconds)
```
[HEALTH A] rx_age=0.02s enq_age=0.02s sent_age=0.02s transcript_age=1.23s q=8 drop=0 reconn=0 enq=250 sent=248 transcripts=15
[HEALTH B] rx_age=0.03s enq_age=0.03s sent_age=0.03s transcript_age=2.45s q=12 drop=0 reconn=0 enq=255 sent=253 transcripts=8
```

✅ **Healthy Indicators**:
- All `*_age` < 2 seconds
- `q` (queue size) < 20
- `drop` near 0
- `enq ≈ sent` (within 10-20 packets)
- `transcripts` increasing when speaking

❌ **Problem Indicators** (watchdog should trigger):
- `sent_age` > 5s while `enq_age` < 1s
- `transcript_age` > 15s while speaking
- `q` stuck at 100+ for multiple logs
- `drop` rapidly increasing
- `enq >> sent` with growing gap

## Worker Heartbeat (Every 30 seconds)
```
[STREAM-A][W-abcd1234] HEARTBEAT iter=300 q=12 conn=True enq=1500 deq=1495 sent=1490 transcripts=75
```

✅ **Healthy**: All counters increasing steadily

## When Watchdog Triggers (Auto-Recovery)
```
[WATCHDOG A] STALL DETECTED: Audio sent recently (2.1s ago) but no transcript for 16.5s. Forcing reconnect...
[STREAM-A][W-abcd1234] Connection closed, attempting reconnection...
[STREAM-A][W-abcd1234] Reconnect: closing old connection and creating new one
[STREAM-A][W-abcd1234] Reconnect: SUCCESS (connection swapped, total reconnects: 1)
[HEALTH A] rx_age=0.02s enq_age=0.02s sent_age=0.02s transcript_age=0.45s q=5 drop=0 reconn=1 ...
```

✅ **Auto-recovery successful**: System continues normally after reconnect

## Send Timeout Detection
```
[STREAM-A][W-abcd1234] TIMEOUT: conn.send() blocked for >2.0s
[STREAM-A][W-abcd1234] Send TIMEOUT: Marking connection as closed
[STREAM-A][W-abcd1234] Connection closed, attempting reconnection...
```

✅ **Prevention working**: Send timeout detected before infinite block

## Test Checklist

### 1. Basic Functionality (2 minutes)
- [ ] Backend starts without errors
- [ ] Open http://localhost:8000
- [ ] Click "Start Audio Capture"
- [ ] Speak into microphone
- [ ] Transcripts appear in UI
- [ ] Health logs appear every 5 seconds

### 2. Extended Test (5 minutes)
- [ ] Leave running for 5 minutes with conversation/audio
- [ ] Transcripts continue appearing throughout
- [ ] Queue size stays < 50 most of the time
- [ ] Drops stay at 0 or increase very slowly
- [ ] Worker heartbeat appears every 30 seconds
- [ ] No reconnections (unless network issues)

### 3. Faulthandler Verification (30 seconds)
- [ ] Check stderr/console for thread dumps every 30 seconds
- [ ] Should show all active threads with stack traces
- [ ] Worker threads should be in recv/send operations

### 4. Counter Verification
Watch health logs and verify:
- [ ] `enq` increasing by ~50/sec (match TCP rate)
- [ ] `sent` increasing at same rate as `enq`
- [ ] `transcripts` increasing when speaking (5-20/min)
- [ ] Gap between `enq` and `sent` stays < 20 packets

### 5. Stress Test (Optional)
If you have a reliable way to reproduce the original stall:
- [ ] Reproduce stall condition
- [ ] Observe watchdog trigger within 5-20 seconds
- [ ] System auto-recovers and continues
- [ ] No manual intervention needed

## Troubleshooting Quick Reference

| Symptom | Likely Cause | Expected Behavior |
|---------|--------------|-------------------|
| No transcripts | Silent audio / API key issue | Check `enq` and `sent` counters |
| `sent` << `enq` | Send blocking | Timeout wrapper should trigger |
| `transcript_age` > 15s | Deepgram not responding | Watchdog 1 triggers reconnect |
| `q` stuck > 100 | Worker stalled | Watchdog 2 triggers reconnect |
| No heartbeat | Worker thread dead | Check for exception traceback |
| Continuous reconnects | Network issues | Check network/firewall |

## Performance Baselines

**Normal Operation**:
- Enqueue rate: ~50 packets/sec (96KB/s ÷ 1920 bytes)
- Send rate: ~50 packets/sec
- Queue size: 5-20 packets
- Transcript rate: 5-20/min (when speaking)
- Drops: 0-5/min

**System Healthy If**:
- `enq ≈ sent` (within 20 packets)
- `q` < 50 most of the time
- `transcript_age` < 5s when speaking
- No watchdog triggers

**System Should Auto-Recover If**:
- `transcript_age` > 15s (Watchdog 1)
- `q` > 100 for >5s (Watchdog 2)
- `conn.send()` blocks > 2s (Timeout wrapper)

## Success Criteria

✅ **Fix Successful If**:
1. System runs for >5 minutes without manual intervention
2. Transcripts continue appearing throughout
3. Queue size stays manageable (< 50 typical)
4. No silent stalls (watchdog catches and recovers)
5. Health logs show counters increasing steadily

❌ **Fix Failed If**:
1. Transcripts stop and no watchdog triggers
2. Queue fills and stays at 150 with no recovery
3. Worker heartbeat stops appearing
4. System needs manual restart to recover

## Logs to Save for Analysis

If issues persist, save these logs:
1. Full console output from startup to stall
2. Last 10 health logs before stall
3. Last worker heartbeat before stall
4. Faulthandler thread dump during stall (if available)
5. Exception tracebacks (if any)

Send to developer for further analysis.
