# Bug Fixes: Microphone Silent + Gemini Provider Issues

## Overview
This document describes the fixes for two critical bugs:
1. **MIC stream silent** - Not transcribing while LOOPBACK works
2. **Gemini provider errors** - "Unable to analyze: Gemini provider not available or API key missing"

## Bug 1: Microphone Silent / Not Transcribing

### Root Causes
1. **Wrong device selected** - Windows may default to wrong capture device (e.g., Voicemeeter virtual device instead of physical microphone)
2. **No visibility into audio levels** - Difficult to diagnose "connected but silent" vs "not capturing"
3. **Missing diagnostics** - No way to see which device was selected or if audio levels are present

### Fixes Applied

#### A) Engine: Device Selection Support (`engine/src/main.cpp`)
Added support for selecting microphone device via environment variables:

**New Environment Variables:**
- `MIC_DEVICE_NAME` - Substring match on device friendly name (case-insensitive)
  - Example: `set MIC_DEVICE_NAME=USB Microphone`
  - Example: `set MIC_DEVICE_NAME=Realtek`
- `MIC_DEVICE_ID` - Exact match on Windows device ID

**What it does:**
1. On startup, enumerates all active capture devices
2. Prints device list with friendly names and IDs
3. If `MIC_DEVICE_NAME` or `MIC_DEVICE_ID` is set, selects matching device
4. Otherwise falls back to Windows default device
5. Logs which device was selected

**Example Output:**
```
[MIC] === AUDIO DEVICE LIST ===
[MIC] Found 3 active capture device(s):
[MIC]   [0] Microphone (Realtek High Definition Audio)
[MIC]       ID: {0.0.0.00000000}.{abc123...}
[MIC]   [1] VoiceMeeter Output (VB-Audio VoiceMeeter VAIO)
[MIC]       ID: {0.0.1.00000000}.{def456...}
[MIC]       -> MATCHED by MIC_DEVICE_NAME (contains "voicemeeter")
[MIC]   [2] USB Microphone (C920 HD Pro Webcam)
[MIC]       ID: {0.0.1.00000000}.{ghi789...}
[MIC] === END DEVICE LIST ===
[MIC] Using SELECTED device
[MIC] Selected device name: VoiceMeeter Output (VB-Audio VoiceMeeter VAIO)
```

#### B) Engine: RMS/Peak Logging (`engine/src/main.cpp`)
Added audio level monitoring every 5 seconds:

**New Functions:**
- `compute_audio_stats()` - Computes RMS and peak from int16 samples
- Logs audio levels periodically in capture loop

**Example Output:**
```
[MIC] Audio level: RMS=1523, peak=4567 (samples=240000)
[LOOPBACK] Audio level: RMS=8934, peak=18234 (samples=240000)
```

**Interpretation:**
- RMS < 100: Likely silent (mic not picking up audio)
- RMS 100-500: Very quiet (check volume/gain)
- RMS 500-5000: Normal speech
- RMS > 5000: Loud audio or clipping

#### C) Python Backend: Health Signals (`backend/audio_engine.py`)
Enhanced `/audio/status` endpoint to expose diagnostic information:

**New Fields in Response:**
```json
{
  "mic": {
    "tcp_connected": true,
    "bytes_received": 1920000,
    "bytes_per_sec": 192000,
    "reconnect_count": 0,
    "last_rx_age_ms": 15,
    "drops": 0,
    "silent": false,
    "warning": null
  },
  "loopback": {
    "tcp_connected": true,
    "bytes_received": 3840000,
    "bytes_per_sec": 384000,
    "silent": false,
    "warning": null
  }
}
```

**Silence Detection:**
- If `bytes_per_sec < 20000` for > 5 seconds AND `tcp_connected == true`:
  - Sets `silent: true`
  - Sets `warning: "Mic connected but silent — check Windows mic permissions, correct device selection (MIC_DEVICE_NAME), or volume level"`

### How to Use

#### Step 1: Rebuild Engine
```bash
cd engine
build.bat
```

#### Step 2: Identify Correct Microphone
Run the engine to see device list:
```bash
engine\build\Release\audio_engine.exe
```

Look for your physical microphone in the device list.

#### Step 3: Set Environment Variable (if needed)
If the wrong device is selected by default:

**Windows (PowerShell):**
```powershell
$env:MIC_DEVICE_NAME="USB Microphone"
```

**Windows (CMD):**
```cmd
set MIC_DEVICE_NAME=USB Microphone
```

**Persistent (add to .env file in project root):**
```
MIC_DEVICE_NAME=USB Microphone
```

#### Step 4: Start Backend
```bash
python -m backend.main
```

Check startup logs for:
```
[MIC] Selected device name: <your microphone>
```

#### Step 5: Check Audio Status
Open `http://localhost:8000/audio/status` in browser or:
```bash
curl http://localhost:8000/audio/status
```

**Expected if working:**
- `mic.tcp_connected: true`
- `mic.bytes_per_sec: ~192000` (for 48kHz mono int16)
- `mic.silent: false`

**If still silent:**
- Check `mic.warning` message
- Check Windows mic permissions (Settings > Privacy > Microphone)
- Try different `MIC_DEVICE_NAME` value
- Check RMS levels in engine logs

---

## Bug 2: Gemini Provider "Not Available" Error

### Root Causes
1. **API key not loaded** - `.env` file not found or not in correct location
2. **google-genai not installed** - Missing required SDK package
3. **Generic error messages** - Unclear what's wrong (key missing vs SDK missing vs API failure)

### Fixes Applied

#### A) Robust SDK Loading (`backend/llm_provider.py`)
Implemented fallback logic for Gemini SDK:

**Attempt 1: google-genai (preferred)**
- Modern HTTP-based SDK
- Better stability and timeout handling
- Installed via: `pip install google-genai`

**Attempt 2: google-generativeai (fallback)**
- Legacy SDK
- Already in pyproject.toml as fallback
- Installed via: `pip install google-generativeai`

**If both fail:**
- Sets `available = False`
- Sets specific error message: `"Gemini SDK not installed (pip install google-genai)"`

#### B) Specific Error Messages (`backend/llm_provider.py`)
Enhanced error reporting to show exactly what's wrong:

**Error Types:**
1. `"GEMINI_API_KEY not set"` - API key missing from environment
2. `"Gemini SDK not installed (pip install google-genai)"` - No SDK available
3. `"Gemini API error: <exception details>"` - API call failed with specific exception

**These errors appear in:**
- Startup logs
- Analysis results (`best_next_question` field)
- `/signals/analysis` endpoint

#### C) Explicit .env Loading (`backend/main.py`)
Changed from implicit to explicit .env loading:

**Before:**
```python
load_dotenv()  # Searches for .env in current dir and parents
```

**After:**
```python
project_root = Path(__file__).parent.parent
env_path = project_root / ".env"
if env_path.exists():
    load_dotenv(env_path)
    print(f"[MAIN] Loaded environment variables from {env_path}")
else:
    load_dotenv()
    print("[MAIN] Using default .env file discovery")
```

This ensures `.env` is loaded from project root, not backend directory.

#### D) Updated Dependencies
**requirements.txt:**
```
google-genai>=1.0.0
numpy>=1.24.0
```

**pyproject.toml:**
```toml
dependencies = [
    "google-genai>=1.0.0",
    "numpy>=1.24.0",
]
```

### How to Use

#### Step 1: Install/Update Dependencies
```bash
pip install -r requirements.txt
```

Or:
```bash
pip install google-genai numpy
```

#### Step 2: Set API Key
Ensure `.env` file exists in project root with:
```
GEMINI_API_KEY=your_api_key_here
```

**Get API key from:**
https://aistudio.google.com/app/apikey

#### Step 3: Start Backend
```bash
python -m backend.main
```

**Check startup logs for:**
```
[GEMINI] Initialized with google-genai SDK, model=gemini-2.0-flash-exp, timeout=8.0s
```

**Or if fallback:**
```
[GEMINI] google-genai not available: <error>
[GEMINI] Initialized with google-generativeai SDK (legacy), model=gemini-2.0-flash-exp
```

**Or if error:**
```
[GEMINI] Error: GEMINI_API_KEY not set
```
or
```
[GEMINI] Error: Gemini SDK not installed (pip install google-genai)
```

#### Step 4: Test Analysis
Speak into microphone and check for signals analysis updates.

**If still getting errors:**
1. Verify `.env` exists in project root (not in `backend/` folder)
2. Check API key format (should be ~40 characters)
3. Test API key manually:
   ```bash
   curl https://generativelanguage.googleapis.com/v1/models/gemini-2.0-flash-exp:generateContent?key=YOUR_API_KEY \
     -H 'Content-Type: application/json' \
     -d '{"contents":[{"parts":[{"text":"Hello"}]}]}'
   ```

---

## Testing the Fixes

### Test 1: Microphone Device Selection
**Setup:**
```bash
set MIC_DEVICE_NAME=USB
engine\build\Release\audio_engine.exe
```

**Expected:**
- Device list printed on startup
- "MATCHED by MIC_DEVICE_NAME" message for USB device
- "Selected device name: <USB device>"

### Test 2: Audio Level Monitoring
**Setup:**
- Start engine and backend
- Speak into microphone

**Expected:**
- Every 5 seconds: `[MIC] Audio level: RMS=<value>, peak=<value>`
- RMS > 100 when speaking
- RMS < 100 when silent

### Test 3: Silence Warning
**Setup:**
- Start backend
- Mute microphone or select wrong device
- Wait 5+ seconds
- Check: `http://localhost:8000/audio/status`

**Expected:**
```json
{
  "mic": {
    "silent": true,
    "warning": "Mic connected but silent — check Windows mic permissions, correct device selection (MIC_DEVICE_NAME), or volume level"
  }
}
```

### Test 4: Gemini SDK Fallback
**Setup:**
```bash
pip uninstall google-genai -y
pip install google-generativeai
python -m backend.main
```

**Expected:**
```
[GEMINI] google-genai not available: No module named 'google.genai'
[GEMINI] Initialized with google-generativeai SDK (legacy), model=gemini-2.0-flash-exp
```

### Test 5: Gemini Error Messages
**Test 5a: Missing API Key**
```bash
# Remove GEMINI_API_KEY from .env
python -m backend.main
```
Expected: `[GEMINI] Error: GEMINI_API_KEY not set`

**Test 5b: Missing SDK**
```bash
pip uninstall google-genai google-generativeai -y
python -m backend.main
```
Expected: `[GEMINI] Error: Gemini SDK not installed (pip install google-genai)`

**Test 5c: API Failure**
```bash
# Set invalid API key in .env
GEMINI_API_KEY=invalid_key
python -m backend.main
```
Expected: Analysis returns error with specific exception message

---

## Summary of Changes

### Files Modified

#### C++ Engine (engine/src/main.cpp)
- Added `get_env_var()` helper for reading environment variables
- Added `wstring_to_string()` for device name conversion
- Added `select_audio_device()` for device enumeration and selection
- Added `compute_audio_stats()` for RMS/peak calculation
- Modified `send_wasapi_audio()` to:
  - Call `select_audio_device()` instead of `GetDefaultAudioEndpoint()`
  - Log device list on startup
  - Log RMS/peak every 5 seconds
  - Accumulate samples for RMS computation

#### Python Backend
- **backend/audio_engine.py**: Enhanced `get_status()` to include:
  - `bytes_per_sec` for mic and loopback
  - `silent` boolean flag
  - `warning` message when silent
  - `drops` counter
  
- **backend/llm_provider.py**: 
  - Refactored `__init__()` to try google-genai then google-generativeai
  - Added `sdk_type` tracking
  - Added `error_message` field for specific errors
  - Split `_call_gemini_api()` into `_call_genai_sdk()` and `_call_legacy_sdk()`
  - Enhanced error messages in all methods
  
- **backend/main.py**:
  - Explicit `.env` loading from project root
  - Log which .env file was loaded

#### Dependencies
- **requirements.txt**: Added `google-genai>=1.0.0` and `numpy>=1.24.0`
- **pyproject.toml**: Updated to match requirements.txt

#### Build Scripts
- **engine/build.bat**: New script to build engine with CMake

---

## Troubleshooting

### Issue: "Device list not showing"
- Engine may not have permission to enumerate devices
- Run as administrator
- Check Windows Device Manager for audio devices

### Issue: "Mic still silent after selecting device"
- Check Windows mic permissions: Settings > Privacy > Microphone
- Check volume: Right-click speaker icon > Open Sound settings > Input device volume
- Try different `MIC_DEVICE_NAME` values
- Check physical connection and mute button on mic

### Issue: "Gemini still not working after fixes"
- Verify API key: `echo %GEMINI_API_KEY%` (Windows CMD) or `echo $env:GEMINI_API_KEY` (PowerShell)
- Test API key in browser: https://aistudio.google.com/app/apikey
- Check internet connection
- Look for specific error in startup logs or analysis response

### Issue: "Build fails"
- Install Visual Studio 2022 with C++ support
- Or install MinGW-w64
- Ensure CMake is in PATH
- Check for errors in build output

---

## Environment Variables Reference

### Audio Engine
| Variable | Description | Example |
|----------|-------------|---------|
| `MIC_DEVICE_NAME` | Substring to match mic friendly name (case-insensitive) | `USB Microphone` |
| `MIC_DEVICE_ID` | Exact Windows device ID | `{0.0.1.00000000}.{abc...}` |

### Backend
| Variable | Description | Example |
|----------|-------------|---------|
| `GEMINI_API_KEY` | Google Gemini API key (required) | `AIza...` |
| `GEMINI_MODEL` | Model to use | `gemini-2.0-flash-exp` |
| `DEEPGRAM_API_KEY` | Deepgram API key for transcription | `abc123...` |
| `LLM_PROVIDER` | LLM provider selection | `gemini` or `mock` |

---

## Next Steps

1. **Rebuild engine**: `cd engine && build.bat`
2. **Install dependencies**: `pip install -r requirements.txt`
3. **Configure .env**: Add `GEMINI_API_KEY` and optionally `MIC_DEVICE_NAME`
4. **Test**: `python -m backend.main`
5. **Monitor**: Check `/audio/status` endpoint for health signals

If issues persist, check startup logs for specific error messages and refer to troubleshooting section above.
