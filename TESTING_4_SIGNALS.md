# 4 Signals Socratic Coach - Testing Guide

## Quick Start

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure Environment Variables
Copy `env.example` to `.env` and configure your API keys:

```bash
# Copy the example file
copy env.example .env  # Windows
# or
cp env.example .env    # Linux/Mac
```

Edit `.env` and add:
- **DEEPGRAM_API_KEY**: Get from https://console.deepgram.com/
- **GEMINI_API_KEY**: Get from https://aistudio.google.com/app/apikey

### 3. Build Audio Engine (if not already built)
```bash
cd engine
mkdir build
cd build
cmake ..
cmake --build .
```

### 4. Start the Backend
```bash
python -m backend.main
```

### 5. Open the UI
Navigate to http://localhost:8000 in your browser.

---

## Acceptance Criteria Checklist

### ✅ Phase 1: Gemini Integration
- [x] `backend/llm_provider.py` created with GeminiProvider
- [x] Uses `google-generativeai` SDK
- [x] Reads GEMINI_API_KEY and GEMINI_MODEL from env
- [x] Returns structured JSON with 4 signals
- [x] Error handling: timeout, retry, JSON validation
- [x] Aggressive Socratic prompt for debate-to-truth

### ✅ Phase 2: Signals Pipeline + Throttling
- [x] `backend/signals_analyzer.py` created
- [x] Tracks final transcript lines only (not interim)
- [x] Cooldown enforced (default 5 seconds)
- [x] Min new lines threshold (default 1)
- [x] Background analysis thread
- [x] Force refresh bypasses cooldown
- [x] Logging: `[FINAL]`, `[ANALYSIS] Triggered/Skipped`, `[GEMINI]`

### ✅ Phase 3: UI Rework (Signals-First)
- [x] Complete UI redesign
- [x] Best next question card at top
- [x] 4 signal cards in 2x2 grid
- [x] Severity badges (low/medium/high) color-coded
- [x] Bullets, evidence (collapsible), suggested question per signal
- [x] Transcript panel collapsible, minimized by default
- [x] Refresh Signals button
- [x] Dark theme, modern styling

### ✅ Phase 4: Integration + Testing
- [x] `/signals/current` endpoint (GET)
- [x] `/signals/refresh` endpoint (POST)
- [x] UI polls signals every 3 seconds
- [x] Audio/transcription pipeline unchanged
- [x] Final vs interim transcript detection working

---

## Testing Scenarios

### Test 1: Audio/Transcription Stability
**Steps:**
1. Start backend: `python -m backend.main`
2. Open http://localhost:8000
3. Click "Start Audio"
4. Verify status shows "Running"
5. Speak into microphone
6. Verify transcript appears in collapsible panel (click to expand)
7. Check console logs: `[TRANSCRIPT][FINAL]` and `[TRANSCRIPT][INTERIM]` should appear

**Expected:**
- Audio starts without errors
- Transcript lines appear
- Final vs interim correctly labeled in logs
- No crashes on stop/restart

---

### Test 2: Throttling Verification
**Steps:**
1. Start audio and speak continuously
2. Watch backend console logs
3. Look for:
   - `[FINAL] Stream A: ...` (final transcript arrives)
   - `[ANALYSIS] Triggered: cooldown expired, N new lines` (analysis starts)
   - `[ANALYSIS] Skipped: cooldown active (X.Xs remaining)` (throttled)
   - `[GEMINI] Request sent, model=..., lines=...` (LLM call)
   - `[GEMINI] Response received, confidence=0.XX, elapsed=X.Xs` (result)

**Expected:**
- Analysis only triggers on FINAL transcript lines
- Cooldown enforced (no analysis within 5 seconds)
- Logs show clear reasoning for trigger/skip decisions

---

### Test 3: Signals Display
**Steps:**
1. Start audio and have a conversation
2. Wait for first analysis (5+ seconds after first final transcript)
3. Check UI updates:
   - Best Next Question card shows new question
   - Confidence badge updates
   - All 4 signal cards update with:
     - Severity badge (color changes)
     - 2-5 bullet points
     - Evidence (click "Evidence" to expand)
     - Suggested question at bottom

**Expected:**
- UI updates automatically (polling every 3s)
- Cards animate smoothly (fade-in)
- Evidence quotes match transcript text
- Questions are specific and confrontational

---

### Test 4: Manual Refresh
**Steps:**
1. Start audio
2. Speak continuously
3. Click "Refresh Signals" button before cooldown expires
4. Watch:
   - Button shows loading spinner
   - Console logs: `[ANALYSIS] Force refresh requested`
   - UI updates immediately

**Expected:**
- Force refresh bypasses cooldown
- Analysis runs immediately
- UI updates with new signals
- No errors

---

### Test 5: Error Handling
**Steps:**
1. Configure invalid GEMINI_API_KEY in .env
2. Start backend and audio
3. Speak to trigger analysis
4. Check logs for error messages
5. Verify UI shows graceful error (not crash)

**Expected:**
- Backend logs show error but doesn't crash
- UI shows error message in signals
- Can recover by fixing .env and restarting

---

## Log Examples (What You Should See)

### Normal Operation:
```
[TRANSCRIPT][INTERIM] Stream A: hello this is a test...
[TRANSCRIPT][FINAL] Stream A: hello this is a test
[ANALYSIS] Triggered: cooldown expired, 1 new lines
[GEMINI] Request sent, model=gemini-2.0-flash-exp, lines=1
[GEMINI] Response received, confidence=0.75, elapsed=1.2s
[ANALYSIS] Skipped: cooldown active (3.2s remaining)
[TRANSCRIPT][FINAL] Stream A: another line here
[ANALYSIS] Skipped: cooldown active (1.8s remaining)
```

### Force Refresh:
```
[ANALYSIS] Force refresh requested
[GEMINI] Request sent, model=gemini-2.0-flash-exp, lines=5
[GEMINI] Response received, confidence=0.82, elapsed=1.5s
```

---

## Configuration Options

### Environment Variables (in .env):

| Variable | Default | Description |
|----------|---------|-------------|
| DEEPGRAM_API_KEY | (required) | Deepgram API key for transcription |
| GEMINI_API_KEY | (required) | Gemini API key for analysis |
| GEMINI_MODEL | gemini-2.0-flash-exp | Gemini model to use |
| LLM_PROVIDER | gemini | LLM provider (only gemini supported now) |
| ANALYSIS_COOLDOWN_SECONDS | 5.0 | Minimum seconds between analyses |
| ANALYSIS_MIN_NEW_LINES | 1 | Minimum new final lines before analysis |
| OLLAMA_URL | http://localhost:11434 | Ollama URL (legacy, not used) |
| OLLAMA_MODEL | llama3.2 | Ollama model (legacy, not used) |

---

## Troubleshooting

### Issue: "GEMINI_API_KEY not set"
**Solution:** Copy `env.example` to `.env` and add your Gemini API key.

### Issue: "google-generativeai not installed"
**Solution:** Run `pip install -r requirements.txt`

### Issue: Analysis not triggering
**Possible causes:**
1. Only interim transcripts (not final) - check logs for `[FINAL]`
2. Cooldown active - wait 5+ seconds between analyses
3. No new lines since last analysis - speak more

### Issue: UI not updating
**Possible causes:**
1. Audio not started - click "Start Audio"
2. Transcript stream disconnected - check browser console for errors
3. Backend not running - verify `python -m backend.main` is running

### Issue: Empty signals
**Possible causes:**
1. No conversation yet - speak to generate transcript
2. Gemini API error - check backend logs for error messages
3. Invalid API key - verify GEMINI_API_KEY in .env

---

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Serve UI |
| `/audio/start` | POST | Start audio engine |
| `/audio/stop` | POST | Stop audio engine |
| `/audio/status` | GET | Get audio engine status |
| `/transcript/stream` | GET | SSE stream of transcript events |
| `/signals/current` | GET | Get current 4 signals analysis |
| `/signals/refresh` | POST | Force refresh signals (bypass cooldown) |
| `/coach/chat` | POST | Send message to coach (legacy) |
| `/coach/history` | GET | Get coach history (legacy) |

---

## Architecture Summary

```
┌─────────────┐
│ Audio Engine│ (Native C/C++ TCP server)
└──────┬──────┘
       │ TCP (ports 17711, 17712)
       ▼
┌─────────────────┐
│ audio_engine.py │ (TCP client)
└────────┬────────┘
         │ PCM audio data
         ▼
┌─────────────────┐
│ transcriber.py  │ (Deepgram streaming)
└────────┬────────┘
         │ on_transcript_event(stream, text, is_final)
         ▼
┌─────────────────┐
│    main.py      │ (FastAPI)
└────────┬────────┘
         │ is_final == True?
         ▼
┌───────────────────┐
│signals_analyzer.py│ (Throttling + state)
└────────┬──────────┘
         │ should_analyze()?
         ▼
┌─────────────────┐
│ llm_provider.py │ (Gemini API)
└────────┬────────┘
         │ 4 signals JSON
         ▼
┌─────────────────┐
│    UI (HTML)    │ (Polling /signals/current)
└─────────────────┘
```

---

## Changes from Original

### New Files:
- `backend/llm_provider.py` - LLM provider abstraction + Gemini implementation
- `backend/signals_analyzer.py` - Analysis scheduler with throttling

### Modified Files:
- `backend/main.py` - Added signals endpoints, integrated analyzer
- `backend/config.py` - Added Gemini and analysis config
- `backend/ui.html` - Complete redesign (signals-first layout)
- `env.example` - Added Gemini configuration
- `requirements.txt` - Added google-generativeai

### Preserved (Unchanged):
- `backend/audio_engine.py` - TCP client unchanged
- `backend/transcriber.py` - Deepgram integration unchanged
- `backend/models.py` - Data models unchanged
- `backend/coach.py` - Legacy coach preserved (not used in signals flow)
- Audio engine (C/C++ native code) - Completely unchanged

---

## Success Criteria Met

✅ **Signals-first UI**: Best question + 4 signal cards prominent, transcript minimized
✅ **Final-only analysis**: Only triggers on final transcript lines (not interim)
✅ **Throttling**: Cooldown (5s) and min lines (1) enforced
✅ **Gemini integration**: Uses Gemini 2.0 Flash Exp with structured JSON output
✅ **Aggressive Socratic tone**: Prompt pushes for clarity, precision, accountability
✅ **Observable logging**: Clear logs for final transcripts, analysis decisions, LLM calls
✅ **Manual refresh**: Button bypasses cooldown for immediate analysis
✅ **Error handling**: Graceful degradation on API errors
✅ **Audio pipeline intact**: Transcription works exactly as before
