# Testing Checklist: Transcript Buffer & Analysis Debug Fix

## Pre-Test Setup

- [ ] Backend running: `python -m backend.main`
- [ ] Frontend running: `cd frontend && npm run dev`
- [ ] `.env` file configured with API keys
- [ ] Browser console open (F12) for logging inspection

## Test 1: Basic Transcript Capture

### Steps
1. [ ] Open frontend at http://localhost:3000
2. [ ] Click "Start Audio" button
3. [ ] Speak into microphone OR play audio (e.g., YouTube video)
4. [ ] Wait 30 seconds

### Expected Results
- [ ] Transcript panel shows events appearing in real-time
- [ ] Green lines for Mic (A), blue lines for Loopback (B)
- [ ] Timestamps update continuously
- [ ] "X lines shown, Y total final events" counter increases

### Backend Logs to Check
```
[TRANSCRIPT][FINAL] Stream A: Hello world...
[TRANSCRIPT][FINAL] Stream B: Response text...
```

---

## Test 2: Transcript Buffer Stats

### Steps
1. [ ] After 2-3 minutes of audio capture
2. [ ] Click "🔍 Stats" button in Transcript panel
3. [ ] Review stats display

### Expected Results
- [ ] Total events in memory: > 100
- [ ] Final events: < Total events (some interim events)
- [ ] Buffer duration: ~2-3 minutes
- [ ] Earliest/latest timestamps shown
- [ ] Note: "(Displaying last 100 events, full buffer used for analysis)"

---

## Test 3: Tool Debug Panel (Empty Buffer)

### Steps
1. [ ] Restart backend and frontend (clear buffer)
2. [ ] Start Audio but DON'T speak
3. [ ] Choose "Socratic Question" tool
4. [ ] Click "🔍 Debug" button
5. [ ] Click "Run"

### Expected Results
- [ ] Error message: "No transcript recorded yet. Wait for speech to be transcribed."
- [ ] Debug panel shows:
  - Buffer: 0 final events
  - Window events: 0
- [ ] Browser console logs request/response

### Backend Logs to Check
```
[ANALYZE/SOCRATIC] === Starting Analysis ===
[ANALYZE/SOCRATIC] Transcript buffer size: 0 events
[TRANSCRIPT_WINDOW] No events in buffer
[ANALYZE/SOCRATIC] ERROR: No transcript recorded yet...
```

---

## Test 4: Tool Debug Panel (Insufficient Duration)

### Steps
1. [ ] Capture 2 minutes of audio
2. [ ] Choose any tool
3. [ ] Enable debug with "🔍 Debug"
4. [ ] Select lookback: **10 minutes**
5. [ ] Click "Run"

### Expected Results
- [ ] Error message: "Only 2.0 minutes of transcript available. Try shorter lookback or wait for more speech."
- [ ] Debug panel shows:
  - Buffer: ~X final events
  - Buffer duration: ~2.0 minutes
  - Requested lookback: 10 minutes
  - Window events: ~X (uses all available)

### Backend Logs to Check
```
[TRANSCRIPT_WINDOW] Buffer time range: 2.05 minutes
[TRANSCRIPT_WINDOW] Requested lookback: 10.0m, Actual: 2.05m
[ANALYZE/...] NOTE: Requested 10m but only 2.05m available
```

---

## Test 5: Successful Analysis with Adequate Data

### Steps
1. [ ] Capture 5+ minutes of audio with varied speech
2. [ ] Choose "Socratic Question" tool
3. [ ] Enable debug: "🔍 Debug"
4. [ ] Select lookback: **3 minutes**
5. [ ] Speaker: **All**
6. [ ] Click "Run"

### Expected Results
- [ ] Result card appears with actual question
- [ ] No "No question generated" generic error
- [ ] Debug panel shows:
  - Buffer: 200+ final events
  - Buffer duration: 5+ minutes
  - Requested lookback: 3 minutes
  - Window events: ~100-150 (3 min subset)
  - Tokens: e.g., "2400 → 1180 (compressed)"

### Backend Logs to Check
```
[ANALYZE/SOCRATIC] === Starting Analysis ===
[ANALYZE/SOCRATIC] Transcript buffer size: 250 events
[TRANSCRIPT_WINDOW] Buffer: 250 total events, 200 final events
[TRANSCRIPT_WINDOW] Buffer time range: 5.50 minutes
[TRANSCRIPT_WINDOW] Extracted 120 events
[TRANSCRIPT_WINDOW] First line: [A] So the main argument...
[TRANSCRIPT_WINDOW] Last line: [B] I disagree because...
[COMPRESS] Input: 120 events, 3200 tokens
[COMPRESS] Compressed to 1180 tokens (kept 4 + 10 events)
[GEMINI] Analysis request sent, model=gemini-2.0-flash, transcript_length=3200
[GEMINI] Response received, elapsed=2.1s
[ANALYZE/SOCRATIC] Analysis complete: {"question": "...", ...}
```

---

## Test 6: Speaker Filter - Valid

### Steps
1. [ ] Ensure both speakers have spoken
2. [ ] Choose "Fact-Check Extraction" tool
3. [ ] Enable debug
4. [ ] Select lookback: **3 minutes**
5. [ ] Speaker: **Speaker A (Mic)**
6. [ ] Click "Run"

### Expected Results
- [ ] Result card shows claims only from Speaker A
- [ ] Debug panel shows:
  - Speaker filter: A
  - Window events: ~50-80 (only A events from 3 min)

### Backend Logs to Check
```
[TRANSCRIPT_WINDOW] Speaker filter: A
[TRANSCRIPT_WINDOW] Extracted 65 events
[TRANSCRIPT_WINDOW] First line: [A] ...
[TRANSCRIPT_WINDOW] Last line: [A] ...
```

---

## Test 7: Speaker Filter - No Matching Events

### Steps
1. [ ] Only Speaker A has spoken (no B events)
2. [ ] Choose any tool
3. [ ] Select lookback: **3 minutes**
4. [ ] Speaker: **Speaker B (Loopback)**
5. [ ] Click "Run"

### Expected Results
- [ ] Error: "No transcript from Speaker B in selected window. Try 'All speakers' or wait for more speech."
- [ ] Debug panel shows:
  - Speaker filter: B
  - Window events: 0

---

## Test 8: Long Session (30 Minutes)

### Steps
1. [ ] Run audio capture for 30 minutes
2. [ ] Monitor transcript panel stats periodically
3. [ ] After 30 minutes, select lookback: **30 minutes**
4. [ ] Run analysis

### Expected Results
- [ ] Transcript buffer stats show:
  - Total events: 1500-2000 (approaching maxlen)
  - Buffer duration: ~30 minutes
- [ ] Analysis with 30-minute lookback succeeds
- [ ] Debug shows window_events close to buffer size
- [ ] Compression likely occurs (tokens > 1200)

### Backend Logs to Check
```
[TRANSCRIPT_WINDOW] Buffer: 2000 total events, 1850 final events
[TRANSCRIPT_WINDOW] Buffer time range: 30.25 minutes
[COMPRESS] Input: 1850 events, 52000 tokens
[COMPRESS] Compressed to 1180 tokens (kept 4 + 10 events)
```

---

## Test 9: Mic Bleed / Echo Scenario

### Steps
1. [ ] Play YouTube debate on laptop speakers
2. [ ] Microphone picks up speaker audio (mic bleed)
3. [ ] Both streams A and B contain similar content
4. [ ] Run analysis on any tool

### Expected Results
- [ ] Tools still produce output (don't fail due to similarity)
- [ ] Results may show both speakers with similar claims/arguments
- [ ] No requirement for distinct speakers

---

## Test 10: All 6 Tools

### For each tool, verify it works with adequate transcript:

#### Socratic Question
- [ ] Returns: `question`, `targets`, `speaker`
- [ ] Question is under 40 words
- [ ] Not generic "No question generated"

#### Fact-Check Extraction
- [ ] Returns: `claims` array
- [ ] Each claim has: `claim`, `speaker`, `verifiability`, `verification_method`, `currently_supported`
- [ ] Not generic "No claims found"

#### Good Faith Analysis
- [ ] Returns: `speakers` dict with A and B
- [ ] Each has: `honesty_score`, `good_faith_indicators`, `bad_faith_indicators`

#### Steelman + Crux
- [ ] Returns: `speakers` dict, `crux`, `resolution_condition`
- [ ] Steelman strengthens both arguments

#### Fallacy & Repair
- [ ] Returns: `issues` array
- [ ] Each has: `speaker`, `quote`, `fallacy_type`, `repair_suggestion`
- [ ] Not generic "No issues found"

#### What Would Change Your Mind
- [ ] Returns: `speakers` dict, `shared_crux`, `convergence_question`
- [ ] Each speaker has: `core_claim`, `key_assumption`, `update_condition`, `test_question`

---

## Test 11: Browser Console Logging

### Check console logs include:

```javascript
[SOCRATIC] Running analysis: {lookback_minutes: 3, speaker_filter: null}
[SOCRATIC] Response: {id: "...", tool: "socratic", result: {...}, meta: {...}}
```

---

## Test 12: Mock Provider (Optional)

### Steps
1. [ ] Stop backend
2. [ ] Edit `.env`: `LLM_PROVIDER=mock`
3. [ ] Restart backend
4. [ ] Run any tool analysis

### Expected Results
- [ ] Mock results returned instantly
- [ ] Prefix "Mock:" in all outputs
- [ ] Same structure as real Gemini results
- [ ] Mock provider respects empty transcript validation

---

## Pass Criteria Summary

✅ All acceptance criteria met:

1. [ ] After 10 minutes of audio, 10-minute lookback produces non-empty results
2. [ ] UI displays last 100 lines but analysis uses full buffer (up to 2000 events)
3. [ ] Insufficient duration shows helpful error with actual duration
4. [ ] Empty windows explain real reason (not generic "No X found")
5. [ ] Debug metadata visible in UI and console
6. [ ] Backend logs show detailed extraction/compression info
7. [ ] Tools work with mic bleed (similar speakers)
8. [ ] All 6 tools produce structured output with adequate transcript

---

## Regression Checks

- [ ] Existing transcript display still works (shows last 100 lines)
- [ ] Audio start/stop still works
- [ ] Result cards can be copied, deleted, parked
- [ ] Tool panels can be collapsed, reordered (drag-drop)
- [ ] Parking lot persists in localStorage
- [ ] SSE stream reconnects on error

---

## Known Limitations (Not Bugs)

1. **Buffer size cap**: 2000 events = ~30 minutes at 1 line/sec. Longer sessions may lose early events.
2. **No persistence**: Restarting backend clears transcript buffer.
3. **Speaker labeling**: Only A/B, no names or auto-detection of multiple participants.
4. **Compression necessary**: Long transcripts compressed to fit token limits.

---

## Troubleshooting

### Issue: "No transcript recorded yet" persists
- Check microphone permissions
- Check Deepgram API key is valid
- Check backend logs for Deepgram errors
- Try speaking louder or playing louder audio

### Issue: Debug panel not showing
- Ensure you clicked "🔍 Debug" button
- Check browser console for errors
- Refresh page and try again

### Issue: Empty results despite transcript
- Check debug panel: window_events = 0?
- Check speaker filter matches available speakers
- Check lookback doesn't exceed buffer duration
- Check backend logs for LLM errors

### Issue: Compression too aggressive
- Default max_tokens = 1200
- Long transcripts keep first 4 + last 10 events
- Consider increasing max_tokens in `transcript_utils.py`

---

## Success Indicators

After completing all tests, you should observe:

1. **Transparency**: Always know what's being analyzed (debug panels, logs)
2. **Helpful Errors**: Errors explain what's wrong and how to fix
3. **Longer Lookbacks**: Can analyze up to 30 minutes of transcript
4. **Better UX**: Stats show buffer is working even when UI only displays 100 lines
5. **Confidence**: Tools produce meaningful output when given adequate transcript data
