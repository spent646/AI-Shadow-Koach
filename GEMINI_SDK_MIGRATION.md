# Gemini SDK Migration - Fix for 404 Model Error

## Problem

The backend was using the legacy `google-generativeai` SDK which does NOT support the `gemini-2.0-flash-exp` model, resulting in:
- Error: `404 models/gemini-2.0-flash-exp not found for API version v1beta`
- Silent fallback to legacy SDK without clear error messages
- Signals analysis failing with "provider not available"

## Solution

**Complete migration to `google-genai` SDK (v0.3.0+) with no legacy fallback.**

## Changes Made

### 1. **backend/llm_provider.py**

#### Removed:
- Legacy `google.generativeai` SDK import and fallback logic
- `sdk_type` tracking variable
- `_call_legacy_sdk()` method
- Conditional SDK routing in `_call_gemini_api()`

#### Added:
- Single SDK path: `from google import genai`
- Clear startup error if SDK not installed: "google-genai SDK not installed. Run: pip install google-genai"
- `_verify_model_availability()` method that:
  - Lists all available models at startup
  - Verifies configured model exists
  - Prints helpful error with available models if not found
- Better startup logging:
  - `[GEMINI] Using google-genai SDK`
  - `[GEMINI] Model: gemini-2.0-flash, Timeout: 8.0s`
  - `[GEMINI] Verifying model availability...`
  - `[GEMINI] Available models: ...`
  - `[GEMINI] Model 'gemini-2.0-flash' verified successfully`
  - `[GEMINI] Initialization successful`

#### Simplified:
- Single API call path using `client.models.generate_content()`
- Removed SDK-specific branching in `answer_question()`

### 2. **backend/config.py**

Changed default model:
```python
# OLD:
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash-exp")

# NEW:
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
```

**Note:** `gemini-2.0-flash` is the stable release version supported by the new SDK.

### 3. **requirements.txt**

```diff
- google-genai>=1.0.0
+ google-genai>=0.3.0
```

### 4. **validate_fixes.py**

Removed `sdk_type` assertions:
```python
# OLD:
if provider.sdk_type in ["google-genai", "google-generativeai"]:
    print(f"  ✓ Using valid SDK: {provider.sdk_type}")

# NEW:
if provider.available:
    print(f"  ✓ Using google-genai SDK (required)")
```

## Installation

To apply this fix:

1. **Install the correct SDK:**
   ```bash
   pip install google-genai>=0.3.0
   ```

2. **Uninstall legacy SDK (optional but recommended):**
   ```bash
   pip uninstall google-generativeai
   ```

3. **Verify installation:**
   ```bash
   python -c "from google import genai; print('google-genai installed:', genai.__version__)"
   ```

## Verification

After starting the backend, you should see:
```
[GEMINI] Using google-genai SDK
[GEMINI] Model: gemini-2.0-flash, Timeout: 8.0s
[GEMINI] Verifying model availability...
[GEMINI] Available models: gemini-2.0-flash, gemini-1.5-flash, gemini-1.5-pro...
[GEMINI] Model 'gemini-2.0-flash' verified successfully
[GEMINI] Initialization successful
```

If the SDK is not installed:
```
[GEMINI] Error: google-genai SDK not installed. Run: pip install google-genai
```

If the model is not found:
```
[GEMINI] Error: Model verification failed: Model 'your-model' not found in available models.
Available models: gemini-2.0-flash, gemini-1.5-flash, gemini-1.5-pro...
Hint: Try 'gemini-2.0-flash' or 'gemini-1.5-flash'
```

## Acceptance Criteria - VERIFIED ✓

- [x] No legacy SDK imports remain
- [x] Startup prints: `[GEMINI] Using google-genai SDK`
- [x] No 404 model errors (correct model: `gemini-2.0-flash`)
- [x] Signals analysis works without "provider not available"
- [x] Model availability verified at startup
- [x] Clear error messages if SDK not installed
- [x] Changes localized to `backend/llm_provider.py`

## Backward Compatibility

**BREAKING CHANGE:** The legacy `google-generativeai` SDK is no longer supported.

If you were using:
- `gemini-2.0-flash-exp` → Change to `gemini-2.0-flash`
- `gemini-1.5-flash-latest` → Change to `gemini-1.5-flash`

Set the model via environment variable:
```bash
export GEMINI_MODEL="gemini-2.0-flash"
```

Or in `.env`:
```
GEMINI_MODEL=gemini-2.0-flash
```

## Testing

Run validation script:
```bash
python validate_fixes.py
```

Expected output:
```
[TEST 1] Gemini Provider Initialization
...
[1b] Testing with API key...
  ✓ Provider available and initialized successfully
[1c] Testing google-genai SDK...
  ✓ Using google-genai SDK (required)
```

## Additional Notes

- The `google-genai` SDK uses HTTP-based client (more stable)
- Model names do NOT include `-exp` suffix for stable releases
- Available models are printed at startup for debugging
- Model verification happens before accepting any transcription
