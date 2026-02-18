# Quick Debug Reference: Empty Tool Outputs

## Symptom
Tools return "No question generated", "No claims found", "No issues found" etc.

## Debug Steps (In Order)

### 1. Check Transcript UI Stats
Click **🔍 Stats** in Transcript panel

**Look for:**
- Total final events: `0` ❌ → No speech transcribed yet
- Total final events: `> 0` ✅ → Speech is being captured
- Buffer duration: `2.0 minutes` → You have 2 minutes of data
- Earliest/latest timestamps → Verify they're recent

**If 0 events:**
- Wait longer for speech
- Check microphone permissions
- Check Deepgram API key
- Speak louder or play louder audio

---

### 2. Enable Tool Debug Panel
On any tool, click **🔍 Debug** button

---

### 3. Run Analysis
Click **Run** button

---

### 4. Check Debug Panel After Run

**Buffer stats:**
```
Buffer: 0 final events          ❌ No speech captured
Buffer: 150 final events        ✅ Good
Buffer duration: 2.0 minutes    (Available data)
```

**Requested lookback:**
```
Requested lookback: 10 minutes
Buffer duration: 2.0 minutes    ❌ Mismatch! Use shorter lookback
```

**Speaker filter:**
```
Speaker filter: B
Window events: 0                ❌ No events from Speaker B
                                   Try "All" or wait for B to speak
```

**Window events:**
```
Window events: 0                ❌ Empty window → Check above issues
Window events: 120              ✅ Good
```

**Tokens:**
```
Tokens: 2400 (uncompressed)     ✅ Good amount of text
Tokens: 150 (compressed)        ⚠️  Very little text, may not be enough
```

---

### 5. Check Browser Console (F12)

Look for logs like:
```javascript
[SOCRATIC] Running analysis: {lookback_minutes: 10, speaker_filter: null}
[SOCRATIC] Response: {error: "Only 2.0 minutes...", meta: {...}}
```

**Common errors in response:**
- `"No transcript recorded yet"` → Wait for speech
- `"Only X minutes of transcript available"` → Use shorter lookback
- `"No transcript from Speaker Y"` → Change speaker filter to "All"
- `"Gemini API error: ..."` → API key or model issue

---

### 6. Check Backend Logs

**Look for this sequence:**

```
[ANALYZE/SOCRATIC] === Starting Analysis ===
[ANALYZE/SOCRATIC] Requested lookback: 10.0m, Speaker filter: None
[ANALYZE/SOCRATIC] Transcript buffer size: 150 events

[TRANSCRIPT_WINDOW] Buffer: 150 total events, 120 final events
[TRANSCRIPT_WINDOW] Buffer time range: 5.50 minutes
[TRANSCRIPT_WINDOW] Requested lookback: 10.0m, Actual: 5.50m
[TRANSCRIPT_WINDOW] Speaker filter: All
[TRANSCRIPT_WINDOW] Extracted 120 events
[TRANSCRIPT_WINDOW] First line: [A] So the main point is...
[TRANSCRIPT_WINDOW] Last line: [B] I disagree because...

[COMPRESS] Input: 120 events, 3200 tokens
[COMPRESS] Compressed to 1180 tokens (kept 4 + 10 events)

[ANALYZE/SOCRATIC] Running LLM analysis on 120 events...
[GEMINI] Analysis request sent, model=gemini-2.0-flash, transcript_length=3200
[GEMINI] Response received, elapsed=2.3s
[ANALYZE/SOCRATIC] Analysis complete: {"question": "...", ...}
[ANALYZE/SOCRATIC] === Analysis Complete ===
```

**Red flags in logs:**
- `Extracted 0 events` → Empty window (check earlier logs for why)
- `EXCEPTION:` → Error occurred, read traceback
- `Timeout` → Gemini API slow, try again
- `API Authentication Error` → Check GEMINI_API_KEY

---

## Quick Fixes

### Fix 1: Not Enough Data
**Problem:** Buffer < Requested lookback
**Solution:** Use shorter lookback (1m or 3m) OR wait longer

### Fix 2: Wrong Speaker Filter
**Problem:** Speaker B selected but only A has spoken
**Solution:** Select "All" speakers

### Fix 3: No Speech Transcribed
**Problem:** Buffer = 0 events
**Solution:**
1. Check backend logs for Deepgram errors
2. Verify DEEPGRAM_API_KEY is set
3. Check microphone permissions
4. Speak into microphone or play audio
5. Wait 10-20 seconds for first transcript

### Fix 4: Gemini API Error
**Problem:** "Gemini API error: ..."
**Solution:**
1. Verify GEMINI_API_KEY is set and valid
2. Check model name in .env: `GEMINI_MODEL=gemini-2.0-flash`
3. Try mock mode: `LLM_PROVIDER=mock` (for testing)

### Fix 5: Results Still Empty with Good Data
**Problem:** Window events > 0 but tools return "No X found"
**Solution:**
- This may be legitimate (transcript doesn't contain analyzable content)
- Check backend logs for actual LLM response
- Try different transcript content (debate, argument, factual claims)
- Try mock mode to verify system works

---

## Expected Normal Behavior

### With Adequate Data (5+ minutes, varied speech):

**Socratic Question:** Returns 1 specific question
- ✅ "What evidence supports the claim that X causes Y?"
- ❌ "No meaningful Socratic question available." (if transcript is too generic)

**Fact-Check Extraction:** Returns 1-5 claims
- ✅ List of factual claims with verifiability ratings
- ❌ Empty claims array if transcript contains only opinions

**Good Faith Analysis:** Returns per-speaker scores
- ✅ Honesty scores, indicators for both speakers
- ❌ Rarely empty (usually returns something)

**Steelman + Crux:** Returns strengthened arguments
- ✅ Steelman for A and B, crux, resolution condition
- ❌ May struggle if speakers don't disagree

**Fallacy & Repair:** Returns 0-5 issues
- ✅ List of logical issues with repairs
- ❌ Empty array if no fallacies detected (legitimately clean reasoning)

**What Would Change Your Mind:** Returns epistemic analysis
- ✅ Core claims, assumptions, update conditions for A and B
- ❌ Rarely empty

---

## Still Stuck?

1. **Restart everything:** Backend, frontend, clear browser cache
2. **Try mock mode:** Set `LLM_PROVIDER=mock` to verify system works without API calls
3. **Check all API keys:** GEMINI_API_KEY and DEEPGRAM_API_KEY
4. **Test with known good audio:** Play a podcast or debate loudly
5. **Read full backend logs:** Look for errors or warnings
6. **File a bug report:** Include:
   - Backend logs (full output)
   - Browser console logs
   - Debug panel screenshot
   - Steps to reproduce

---

## Key Insight

**The system is now transparent.** If a tool returns empty results, you can:
1. See exactly how much transcript was analyzed (window_events)
2. See the actual error message explaining why (not generic "No X found")
3. See backend logs showing what was extracted and sent to LLM
4. See token counts and compression info

If window_events > 50 and tokens > 800, you have enough data. Empty results likely mean:
- LLM legitimately didn't find anything (try different content)
- LLM error (check backend logs)
- Tool prompt is too strict (expected behavior for some transcripts)
