# Bug Fix Quick Reference

## ✓ FIXED: Mic Silent / Not Transcribing

### Symptom
- Loopback (YouTube) works but mic doesn't transcribe
- Mic connected but no audio

### Solution
1. **Run engine to see device list:**
   ```bash
   engine\build\Release\audio_engine.exe
   ```

2. **Set correct microphone:**
   ```bash
   set MIC_DEVICE_NAME=USB Microphone
   ```
   (Or add to `.env` file)

3. **Check audio levels in logs:**
   ```
   [MIC] Audio level: RMS=1523, peak=4567
   ```
   - RMS < 100 = Silent
   - RMS 500-5000 = Normal speech

4. **Check health status:**
   ```
   http://localhost:8000/audio/status
   ```
   Look for `mic.silent` and `mic.warning` fields

---

## ✓ FIXED: Gemini "Provider Not Available"

### Symptom
- UI shows "Unable to analyze: Gemini provider not available"

### Solution
1. **Install SDK:**
   ```bash
   pip install google-genai
   ```

2. **Set API key in `.env`:**
   ```
   GEMINI_API_KEY=your_key_here
   ```

3. **Verify startup logs:**
   ```
   [GEMINI] Initialized with google-genai SDK
   ```

4. **Get API key from:**
   https://aistudio.google.com/app/apikey

---

## Quick Commands

### Rebuild Engine
```bash
cd engine
build.bat
cd ..
```

### Install Dependencies
```bash
pip install -r requirements.txt
```

### Run Validation
```bash
python validate_fixes.py
```

### Start Backend
```bash
python -m backend.main
```

### Check Status
```
http://localhost:8000/audio/status
```

---

## Environment Variables (.env)

```
# Required
GEMINI_API_KEY=your_key_here
DEEPGRAM_API_KEY=your_key_here

# Optional: Select specific microphone
MIC_DEVICE_NAME=USB Microphone

# Or use device ID
# MIC_DEVICE_ID={0.0.1.00000000}.{abc...}
```

---

## Diagnostics Checklist

### Mic Not Working?
- [ ] Device list shows your mic?
- [ ] RMS levels > 100 when speaking?
- [ ] bytes_per_sec > 100000 in /audio/status?
- [ ] Windows mic permissions enabled?
- [ ] Mic volume not muted?
- [ ] Correct MIC_DEVICE_NAME set?

### Gemini Not Working?
- [ ] GEMINI_API_KEY in .env?
- [ ] google-genai installed?
- [ ] .env in project root (not backend folder)?
- [ ] API key valid (40 chars, starts with "AIza")?
- [ ] Internet connection working?
- [ ] Startup logs show SDK initialized?

---

## Expected Logs

### On Startup
```
[MAIN] Loaded environment variables from C:\...\AI-Shadow-Koach\.env
[GEMINI] Initialized with google-genai SDK, model=gemini-2.0-flash-exp
[MIC] === AUDIO DEVICE LIST ===
[MIC] Found 3 active capture device(s):
[MIC]   [0] Microphone (Realtek High Definition Audio)
...
[MIC] Selected device name: <your mic>
```

### During Use
```
[MIC] Audio level: RMS=1523, peak=4567 (samples=240000)
[TCP-MIC] rx_bytes/sec=192000, drops=0, qsize=5
```

---

## Error Messages (New!)

### Specific Errors
- ❌ "GEMINI_API_KEY not set" → Add to .env
- ❌ "Gemini SDK not installed" → Run `pip install google-genai`
- ⚠️ "Mic connected but silent" → Check volume/permissions/device selection

---

## Files Modified

### C++ Engine
- ✓ `engine/src/main.cpp` - Device selection + RMS logging

### Python Backend
- ✓ `backend/audio_engine.py` - Health signals
- ✓ `backend/llm_provider.py` - Robust SDK + error messages
- ✓ `backend/main.py` - Explicit .env loading

### Dependencies
- ✓ `requirements.txt` - Added google-genai, numpy
- ✓ `pyproject.toml` - Updated deps

### Documentation
- ✓ `BUG_FIXES.md` - Detailed guide
- ✓ `SUMMARY.md` - Complete summary
- ✓ `QUICK_REFERENCE.md` - This file

---

## Need Help?

1. Run validation: `python validate_fixes.py`
2. Check `BUG_FIXES.md` for detailed troubleshooting
3. Check startup logs for specific error messages
4. Check `/audio/status` for health signals
