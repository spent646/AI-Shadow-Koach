# Worker Loop Flow - Before vs After

## ❌ BEFORE (Broken)

```
┌─────────────────────────────────────────────────────────────┐
│ Worker Loop for Stream A                                     │
└─────────────────────────────────────────────────────────────┘
  │
  ├─ Check if active
  │  └─ Get connection state
  │
  ├─ ⚠️ PROACTIVE RECONNECT CHECK (every 5s)
  │  └─ if time_since_last > 5.0:
  │     ├─ Set connection_closed = True
  │     ├─ Close old connection
  │     └─ PROBLEM: Happens even when healthy!
  │
  ├─ If connection_closed:
  │  └─ Attempt reconnect
  │     ├─ Create new connection
  │     ├─ Send immediate keepalive
  │     └─ PROBLEM: Timer not reset here!
  │
  ├─ Try to get audio from queue (timeout=0.1s)
  │  ├─ If audio available:
  │  │  └─ ⚠️ Send via thread timeout wrapper (complex)
  │  └─ If queue.Empty:
  │     └─ Check if keepalive needed (>2s)
  │        └─ PROBLEM: Only sent when queue empty!
  │
  └─ Loop back
     └─ PROBLEM: After 5s, forces reconnect again!

RACE CONDITION:
┌────────────────────────────────────────────────────────────┐
│ Time  │ Stream A Activity                                  │
├────────────────────────────────────────────────────────────┤
│ 0.0s  │ Connection established, audio flowing            │
│ 5.0s  │ ⚠️ FORCED RECONNECT (healthy connection!)        │
│ 5.1s  │ New connection created                           │
│ 5.2s  │ Immediate keepalive sent                         │
│ 5.3s  │ Queue is empty (just reconnected)                │
│ 5.4s  │ ... waiting for audio ...                        │
│ ...   │ ... 8 more seconds pass ...                      │
│ 13.4s │ ❌ Deepgram times out (no data for 10s)          │
│ 13.5s │ Error callback fires                             │
│ 13.6s │ Reactive reconnect triggered                     │
│ 13.7s │ New connection #2 created                        │
│ 13.8s │ ⚠️ BUT: last_proactive_reconnect still = 5.0s!  │
│ 18.8s │ ⚠️ FORCED RECONNECT AGAIN (>5s since 5.0s)      │
│ ...   │ ♾️ Enters reconnection loop                      │
└────────────────────────────────────────────────────────────┘
```

### Problems with OLD code:

1. **Aggressive forced reconnections** every 5 seconds
2. **Timer bug** - `last_proactive_reconnect` not reset after reactive reconnects
3. **Keepalive gap** - only sent when queue empty, not checked every iteration
4. **Complex send wrapper** - thread-based timeout added race conditions
5. **Lock contention** - callbacks blocked trying to acquire lock during I/O

---

## ✅ AFTER (Fixed)

```
┌─────────────────────────────────────────────────────────────┐
│ Worker Loop for Stream A                                     │
└─────────────────────────────────────────────────────────────┘
  │
  ├─ Check if active
  │  └─ Get connection state
  │
  ├─ ✅ NO PROACTIVE RECONNECT (removed!)
  │
  ├─ If connection_closed (only set by errors):
  │  └─ Attempt reconnect
  │     ├─ Create new connection
  │     └─ Send immediate keepalive
  │
  ├─ ✅ Check if keepalive needed (>3s since last_audio_sent)
  │  └─ Send keepalive if needed
  │     └─ FIXED: Always checked, regardless of queue state!
  │
  ├─ Try to get audio from queue (timeout=0.1s)
  │  ├─ If audio available:
  │  │  └─ ✅ Simple conn.send() (no thread wrapper)
  │  │     └─ Update last_audio_sent
  │  └─ If queue.Empty:
  │     └─ Continue (keepalive handled above)
  │
  └─ Loop back (every ~0.1s)
     └─ ✅ No forced reconnections!

HEALTHY OPERATION:
┌────────────────────────────────────────────────────────────┐
│ Time  │ Stream A Activity                                  │
├────────────────────────────────────────────────────────────┤
│ 0.0s  │ Connection established                           │
│ 0.1s  │ Audio sent (1920 bytes)                          │
│ 0.2s  │ Audio sent (1920 bytes)                          │
│ ...   │ ... audio flowing ...                            │
│ 5.0s  │ ✅ Still sending (no forced reconnect!)          │
│ 10.0s │ ✅ Still sending (connection healthy)            │
│ 15.0s │ User stops speaking                              │
│ 15.1s │ Queue empty                                      │
│ 18.1s │ ✅ Keepalive sent (3s since last audio)          │
│ 21.1s │ ✅ Keepalive sent                                │
│ 24.1s │ ✅ Keepalive sent                                │
│ 25.0s │ User speaks again                                │
│ 25.1s │ Audio sent (1920 bytes)                          │
│ ...   │ ✅ Continues indefinitely without issues!        │
└────────────────────────────────────────────────────────────┘

ERROR RECOVERY (if network hiccup):
┌────────────────────────────────────────────────────────────┐
│ Time  │ Stream A Activity                                  │
├────────────────────────────────────────────────────────────┤
│ 0.0s  │ Connection established, audio flowing            │
│ 30.0s │ Network hiccup (simulated error)                 │
│ 30.1s │ ✅ Error callback sets connection_closed=True    │
│ 30.2s │ ✅ Worker detects closed flag                    │
│ 30.3s │ ✅ Reactive reconnect triggered                  │
│ 30.5s │ ✅ New connection established                    │
│ 30.6s │ ✅ Immediate keepalive sent                      │
│ 30.7s │ ✅ Audio flow resumes                            │
│ 33.7s │ ✅ Keepalive sent (if no audio)                  │
│ 36.7s │ ✅ Keepalive sent                                │
│ ...   │ ✅ Connection remains stable                     │
└────────────────────────────────────────────────────────────┘
```

### Improvements in NEW code:

1. **✅ No forced reconnections** - only reconnect on actual errors
2. **✅ Reliable keepalive** - checked every iteration, sent every 3s
3. **✅ Simple error handling** - clean reconnection path
4. **✅ No timer bugs** - no proactive timer to reset
5. **✅ No complex wrappers** - simple send() with try-catch
6. **✅ Clean shutdown** - graceful thread termination

---

## Key Differences Summary

| Aspect | BEFORE (Broken) | AFTER (Fixed) |
|--------|-----------------|---------------|
| **Reconnection** | Forced every 5s | Only on errors |
| **Keepalive** | Only when queue empty | Every 3s regardless |
| **Send logic** | Thread timeout wrapper | Simple try-catch |
| **Timer management** | Complex, buggy | None needed |
| **Stability** | Reconnection loops | Stable indefinitely |
| **Shutdown** | Could hang | Clean exit |
| **Logging** | Inconsistent DEBUG-H5 | Clean [STREAM-X] |

---

## Why This Fix Works

### 1. Root Cause Eliminated
**Before:** Forced reconnections broke healthy connections  
**After:** Connections stay open indefinitely (as designed)

### 2. Keepalive Guarantee
**Before:** Only sent when queue empty (gaps possible)  
**After:** Checked every 0.1s, sent every 3s (no gaps)

### 3. Simple is Better
**Before:** Complex timeout wrapper, timer management  
**After:** Simple error handling, no timers

### 4. Deterministic Behavior
**Before:** Race conditions, unpredictable reconnection loops  
**After:** Clear state transitions, predictable recovery

---

## Architecture Pattern

```
┌─────────────────────────────────────────────────────────────┐
│                    Audio Engine (C++)                        │
│  ┌──────────────┐              ┌──────────────┐            │
│  │ Mic Capture  │              │   Loopback   │            │
│  │  Port 17711  │              │  Port 17712  │            │
│  └──────┬───────┘              └──────┬───────┘            │
└─────────┼────────────────────────────┼────────────────────┘
          │ TCP                        │ TCP
          │                            │
┌─────────▼────────────────────────────▼────────────────────┐
│              Audio Engine (Python)                         │
│  ┌─────────────────┐          ┌─────────────────┐        │
│  │ _read_mic_stream│          │_read_loopback_  │        │
│  │   (thread)      │          │  stream(thread) │        │
│  └────────┬────────┘          └────────┬────────┘        │
│           │ send_audio("A")            │ send_audio("B") │
└───────────┼────────────────────────────┼─────────────────┘
            │                            │
            ▼                            ▼
┌──────────────────────────────────────────────────────────┐
│          DeepgramTranscriber                              │
│                                                           │
│  ┌───────────────┐              ┌───────────────┐       │
│  │ audio_queue_A │              │ audio_queue_B │       │
│  │  (unbounded)  │              │  (unbounded)  │       │
│  └───────┬───────┘              └───────┬───────┘       │
│          │                              │                │
│  ┌───────▼──────────────┐      ┌────────▼──────────┐   │
│  │ Worker Thread A      │      │ Worker Thread B    │   │
│  │  ┌────────────────┐  │      │  ┌────────────────┐│   │
│  │  │ Every 0.1s:    │  │      │  │ Every 0.1s:    ││   │
│  │  │ 1. Check alive │  │      │  │ 1. Check alive ││   │
│  │  │ 2. Reconnect?  │  │      │  │ 2. Reconnect?  ││   │
│  │  │ 3. Keepalive?  │  │      │  │ 3. Keepalive?  ││   │
│  │  │ 4. Get audio   │  │      │  │ 4. Get audio   ││   │
│  │  │ 5. Send to DG  │  │      │  │ 5. Send to DG  ││   │
│  │  └────────────────┘  │      │  └────────────────┘│   │
│  └───────┬──────────────┘      └────────┬───────────┘   │
└──────────┼─────────────────────────────┼───────────────┘
           │ WebSocket                   │ WebSocket
           ▼                             ▼
┌──────────────────────────────────────────────────────────┐
│               Deepgram Live API                           │
│   ┌──────────────┐              ┌──────────────┐        │
│   │ Stream A     │              │ Stream B     │        │
│   │ (mic)        │              │ (loopback)   │        │
│   └──────┬───────┘              └──────┬───────┘        │
└──────────┼────────────────────────────┼─────────────────┘
           │ Transcript callbacks       │ Transcript callbacks
           ▼                            ▼
     [TRANSCRIPT][FINAL] Stream A    [TRANSCRIPT][FINAL] Stream B
```

### Key Points:
- **Two independent streams** (A and B) with separate workers
- **Each worker** handles keepalive + reconnection for its stream
- **No cross-stream interference** - A failing doesn't affect B
- **Unbounded queues** - audio never dropped
- **Daemon threads** - don't block shutdown
- **Clean separation** - audio capture → queue → send → transcribe

---

## Testing the Fix

Run the app and watch for these patterns:

### ✅ Healthy Stream A:
```
[STREAM-A] Initial connection established successfully
[QUEUE-A] Enqueued 100 audio packets, current queue size: 2
[STREAM-A] Audio flowing: sent 1920 bytes, queue size: 2
[TRANSCRIPT][FINAL] Stream A: hello world
```

### ✅ Idle Stream A (no audio):
```
[STREAM-A] Keepalive sent (idle for 3.1s)
[STREAM-A] Keepalive sent (idle for 3.0s)
[STREAM-A] Keepalive sent (idle for 3.1s)
```

### ✅ Error Recovery:
```
[STREAM-A] Deepgram error callback: Connection closed
[STREAM-A] Connection closed, attempting reconnection...
[STREAM-A] Reconnect: SUCCESS
[STREAM-A] Initial keepalive sent after reconnection
[STREAM-A] Audio flowing: sent 1920 bytes, queue size: 1
```

### ❌ Should NEVER see:
```
PROACTIVE RECONNECT: Stream A running >5.0s  ← REMOVED!
1011: did not receive audio data within timeout ← FIXED!
```

---

**Bottom Line:** The proactive reconnection was like restarting your car every 5 seconds while driving. We stopped doing that, and now it drives smoothly indefinitely.
