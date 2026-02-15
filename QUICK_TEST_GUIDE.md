# Quick Test & Deployment Guide

## Installation

```powershell
# Install new dependency
pip install google-genai>=1.0.0
```

## Testing Checklist

### 1. Unit Tests (2 minutes)
```powershell
python -m pytest tests/test_llm_timeout.py tests/test_loopback_warnings.py -v
```
**Expected**: 28 passed, 0 failed

### 2. Mock Provider Test (1 minute)
```powershell
# Terminal 1: Start with mock
$env:LLM_PROVIDER="mock"
python -m backend.main

# Terminal 2: Trigger analysis
curl http://localhost:8000/signals/refresh
```
**Expected**: Mock Socratic questions appear in UI

### 3. Real Gemini Test (5 minutes)
```powershell
# Set real provider
$env:LLM_PROVIDER="gemini"
python -m backend.main

# Play YouTube audio
# Start speaking to mic
```
**Watch for**:
- ✅ No crashes during analysis
- ✅ Timeout logs if Gemini > 8s: `[GEMINI] Timeout after 8.0s`
- ✅ Loopback warnings if silent: `[AUDIO-WARNING B] Silent for 5.2s while bytes/sec=35000`

### 4. Soak Test (5 minutes)
```powershell
$env:LLM_PROVIDER="mock"
python tests/test_soak.py --duration=300
```
**Expected**: No crashes, connections stable

## Configuration

### Mock Mode (Testing)
```bash
LLM_PROVIDER=mock
```

### Production Mode
```bash
LLM_PROVIDER=gemini
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-2.0-flash-exp
```

### Debug Mode (Optional)
```bash
FAULTHANDLER_DEBUG=1  # Enable periodic thread dumps
```

## Troubleshooting

### "google-genai not installed"
```powershell
pip install google-genai>=1.0.0
```

### Timeout still happening
- Check: `[GEMINI] Timeout after 8.0s` in logs
- This is **expected behavior** when Gemini is slow
- App returns safe error response, doesn't crash

### Loopback warnings appearing
- Check: `[AUDIO-WARNING B] Silent for X.Xs while bytes/sec=XXXXX`
- Verify: YouTube/audio actually playing
- Check: Windows default output device is correct
- Check: Volume not muted

### Analysis not running
- Check logs for `[GEMINI] Request sent, model=...`
- If using real Gemini, verify `GEMINI_API_KEY` set
- Try mock mode first: `$env:LLM_PROVIDER="mock"`

## Rollback Plan

If issues occur, revert to old SDK:

```powershell
pip uninstall google-genai
pip install google-generativeai==0.3.0
```

Then restore these files from git:
- `requirements.txt`
- `backend/llm_provider.py`
- `backend/main.py`

## Success Indicators

✅ Tests pass (28/28)  
✅ Mock provider works  
✅ No crashes with real Gemini  
✅ Timeout handled gracefully  
✅ Loopback warnings appear when silent  
✅ Soak test runs 5 minutes without crash  

## Support

See `IMPLEMENTATION_SUMMARY.md` for full technical details.
