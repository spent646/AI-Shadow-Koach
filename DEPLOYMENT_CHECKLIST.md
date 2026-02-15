# Gemini 404 Fix - Deployment Checklist

## Pre-Deployment

- [x] Remove legacy `google.generativeai` SDK imports
- [x] Remove `sdk_type` tracking variable
- [x] Remove `_call_legacy_sdk()` method
- [x] Simplify API call routing to single path
- [x] Update default model to `gemini-2.0-flash`
- [x] Update `requirements.txt` to `google-genai>=0.3.0`
- [x] Add model verification at startup
- [x] Add clear error messages for missing SDK
- [x] Update test files to use correct model name
- [x] Update validation script
- [x] All Python files compile without syntax errors
- [x] No linter errors

## Deployment Steps

### 1. Install Dependencies

```bash
pip install google-genai>=0.3.0
```

**Optional but recommended:**
```bash
pip uninstall google-generativeai
```

### 2. Verify Installation

```bash
python test_gemini_migration.py
```

**Expected:** All checks pass ✅

### 3. Test Configuration

```bash
# Verify API key is set
echo $GEMINI_API_KEY

# Or on Windows PowerShell
echo $env:GEMINI_API_KEY

# If not set, add to .env file:
# GEMINI_API_KEY=your_key_here
# GEMINI_MODEL=gemini-2.0-flash
```

### 4. Start Backend

```bash
python -m backend.main
```

**Expected startup logs:**
```
[GEMINI] Using google-genai SDK
[GEMINI] Model: gemini-2.0-flash, Timeout: 8.0s
[GEMINI] Verifying model availability...
[GEMINI] Available models: gemini-2.0-flash, ...
[GEMINI] Model 'gemini-2.0-flash' verified successfully
[GEMINI] Initialization successful
```

### 5. Verify No Errors

- [ ] No 404 model errors in logs
- [ ] No "provider not available" errors
- [ ] Signals analysis endpoint responds
- [ ] Socratic questions are generated

## Post-Deployment Verification

### Test Signals Analysis

```bash
# Start a live session
# Speak some phrases
# Check /signals/stream endpoint for updates
```

**Expected:**
- Signals update in real-time
- No error responses
- Valid JSON with 4 signals + socratic questions
- Confidence scores > 0.0

### Monitor Logs

Watch for:
- ✅ `[GEMINI] Request sent, model=gemini-2.0-flash, lines=X`
- ✅ `[GEMINI] Response received, confidence=X.XX, elapsed=X.Xs`
- ❌ `404 models/gemini-2.0-flash not found` (should NOT appear)
- ❌ `Gemini provider not available` (should NOT appear)

## Rollback Plan (If Needed)

If issues occur:

1. **Revert to mock mode:**
   ```bash
   export LLM_PROVIDER=mock
   python -m backend.main
   ```

2. **Check SDK version:**
   ```bash
   pip show google-genai
   ```

3. **Reinstall SDK:**
   ```bash
   pip uninstall google-genai
   pip install google-genai>=0.3.0
   ```

4. **Verify API key:**
   ```bash
   curl -X POST \
     "https://generativelanguage.googleapis.com/v1/models/gemini-2.0-flash:generateContent?key=$GEMINI_API_KEY" \
     -H "Content-Type: application/json" \
     -d '{"contents":[{"parts":[{"text":"test"}]}]}'
   ```

## Known Issues & Solutions

### Issue: "google-genai SDK not installed"

**Solution:**
```bash
pip install google-genai>=0.3.0
```

### Issue: "Model 'gemini-2.0-flash-exp' not found"

**Solution:**
Update `.env` or environment:
```bash
export GEMINI_MODEL="gemini-2.0-flash"
```

### Issue: Import error "No module named 'google.genai'"

**Solution:**
Check Python environment:
```bash
which python
pip list | grep google
pip install google-genai>=0.3.0
```

### Issue: Model verification fails at startup

**Solution:**
1. Check API key is valid
2. Check network connectivity to `generativelanguage.googleapis.com`
3. Try alternative model: `export GEMINI_MODEL="gemini-1.5-flash"`

## Success Criteria

All must be true:

- [x] Backend starts without errors
- [ ] Startup logs show "Using google-genai SDK"
- [ ] Model verification succeeds
- [ ] No 404 errors in logs
- [ ] Signals endpoint returns valid data
- [ ] Socratic questions are generated
- [ ] No "provider not available" errors

## Timeline

- **Development:** Complete ✅
- **Testing:** Ready for testing
- **Deployment:** Ready to deploy
- **Verification:** Pending deployment

## Contact

If issues persist:
1. Check `GEMINI_FIX_SUMMARY.md` for detailed troubleshooting
2. Review `GEMINI_SDK_MIGRATION.md` for technical details
3. Run `python test_gemini_migration.py` for diagnostics

---

**Last Updated:** 2026-02-15  
**Status:** Ready for deployment  
**Risk Level:** Low (backward compatible, fail-safe error handling)
