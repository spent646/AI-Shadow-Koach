# Gemini Quick Fix - TL;DR

## What Was Wrong
Your `.env` had `GEMINI_MODEL=gemini-1.5-flash`, but that model **doesn't exist** in the Gemini API.

## What Was Fixed

### 1. Model Name ✅
```bash
# In .env (CHANGED)
GEMINI_MODEL=gemini-2.0-flash  # was: gemini-1.5-flash
```

### 2. Added Runtime Logs ✅
Now at startup you see:
```
[GEMINI] SDK=google-genai version=1.46.0
[GEMINI] model_from_env=gemini-2.0-flash
[GEMINI] using_model=gemini-2.0-flash
[GEMINI] Smoke test passed: OK.
```

### 3. Smoke Test on Startup ✅
Makes a tiny call to verify model works before accepting connections.

### 4. Better Error Messages ✅
Instead of "Unable to analyze", you now get specific errors:
- **401/403**: API key invalid
- **404**: Model not found (with suggestions)
- **429**: Rate limit exceeded
- **Timeout**: Service slow

## Test It

```bash
python -m backend.main
```

**You should see:**
```
[GEMINI] SDK=google-genai version=1.46.0
[GEMINI] model_from_env=gemini-2.0-flash
[GEMINI] using_model=gemini-2.0-flash
[GEMINI] Smoke test passed: OK.
[GEMINI] Initialization complete - ready for analysis
```

## Available Models (Feb 2026)

✅ Valid:
- `gemini-2.0-flash` (recommended, stable)
- `gemini-2.5-flash` (newer, faster)
- `gemini-flash-latest` (always latest)

❌ Invalid:
- `gemini-1.5-flash` (doesn't exist)
- `gemini-2.0-flash-exp` (experimental, removed)

## Files Modified

1. `backend/config.py` - Default model
2. `backend/llm_provider.py` - Logging + smoke test + error handling
3. `.env` - Your model config

## Next Steps

Just run `python -m backend.main` and it should work!
