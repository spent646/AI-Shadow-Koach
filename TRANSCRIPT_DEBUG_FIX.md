# Transcript Buffer & Analysis Debugging Fix

## Problem Summary

One-shot analysis tools were returning empty outputs ("No question generated", "No claims found", etc.) even after 10+ minutes of audio, despite transcript UI showing ~100 lines.

## Root Causes Identified

1. **Limited visibility**: No instrumentation to see what was being analyzed
2. **Backend buffer**: Used deque(maxlen=1000) which could be insufficient for long lookbacks
3. **No error context**: Generic "No X found" errors didn't explain why (empty window vs. truly nothing found)
4. **Frontend display vs. analysis**: UI showed only 100 lines but didn't clarify that full buffer was used for analysis

## Changes Made

### Backend (`backend/`)

#### 1. Enhanced `transcript_utils.py`

**`get_transcript_window()` now returns metadata:**
- Changed return type from `list[TranscriptEvent]` to `tuple[list[TranscriptEvent], dict]`
- Metadata includes:
  - `total_events_available`: Total events in buffer
  - `final_events_in_buffer`: Count of final (not interim) events
  - `earliest_ts` / `latest_ts`: Buffer time range
  - `window_start_ts` / `window_end_ts`: Extracted window range
  - `window_events`: Count of events in extracted window
- Logs comprehensive debugging info:
  - Buffer duration in minutes
  - Requested vs. actual lookback
  - First and last lines of extracted window
  - Warnings when window is empty despite buffer having events

**`compress_transcript_window()` now returns metadata:**
- Changed return type from `str` to `tuple[str, dict]`
- Metadata includes:
  - `events_count`: Input event count
  - `full_tokens`: Token count before compression
  - `compressed_tokens`: Token count after compression
  - `was_compressed`: Boolean indicating if compression occurred
- Logs compression decisions

#### 2. Updated `main.py`

**Increased transcript buffer:**
- Changed from `deque(maxlen=1000)` to `deque(maxlen=2000)`
- Supports ~30 minutes of transcript at 1 line/second

**Refactored analysis endpoints:**
- Created `_handle_analysis_request()` helper to eliminate duplication
- All 6 tool endpoints now use this common handler
- Comprehensive logging for each request:
  - Tool name, lookback minutes, speaker filter
  - Buffer size before extraction
  - Window extraction results
  - LLM analysis results
- Enhanced error messages:
  - "No transcript recorded yet. Wait for speech to be transcribed." (buffer empty)
  - "Only X minutes of transcript available. Try shorter lookback or wait for more speech." (insufficient duration)
  - "No transcript from Speaker X in selected window. Try 'All speakers' or wait for more speech." (speaker filter returned nothing)
- Response now includes `meta` field with all debugging information

#### 3. Enhanced `llm_provider.py`

**Improved empty transcript handling:**
- Checks for empty or whitespace-only transcripts
- Checks for "No transcript available" placeholder message
- Logs transcript length when making API calls

**Mock provider improvements:**
- Added `_check_transcript()` helper
- All mock analysis methods now validate transcript before returning mock data
- Returns proper error dicts when transcript is empty

### Frontend (`frontend/src/`)

#### 4. Updated `types.ts`

**Added `AnalysisMeta` interface:**
```typescript
export interface AnalysisMeta {
  total_events_available?: number;
  lookback_minutes_requested?: number;
  speaker_filter?: string | null;
  earliest_ts?: number;
  latest_ts?: number;
  window_start_ts?: number;
  window_end_ts?: number;
  window_events?: number;
  final_events_in_buffer?: number;
  events_count?: number;
  full_tokens?: number;
  compressed_tokens?: number;
  was_compressed?: boolean;
}
```

**Updated `AnalysisResult`:**
- Added optional `meta?: AnalysisMeta` field
- Added optional `error?: string` field

#### 5. Enhanced `ToolPanel.tsx`

**Added debug functionality:**
- New state: `showDebug` and `lastMeta`
- Debug toggle button next to Run button (🔍)
- Console logging of all requests and responses
- Debug info panel (collapsible) shows:
  - Buffer statistics (total final events, duration)
  - Requested lookback vs. available data
  - Speaker filter applied
  - Window event count
  - Token count and compression status

**Improved error handling:**
- Checks for `response.error` in API response
- Stores and displays metadata even on error
- Shows helpful error messages from backend

#### 6. Enhanced `TranscriptPanel.tsx`

**Added buffer statistics:**
- Shows three counts in header:
  - Lines displayed (last 100)
  - Total final events in memory
  - Buffer duration in minutes
- Stats toggle button (🔍)
- Expandable stats panel showing:
  - Total events vs. final events
  - Interim event count
  - Earliest/latest timestamps
  - Buffer duration
  - Note clarifying display limit vs. analysis buffer

**Improved clarity:**
- Comment: "(Displaying last X events, full buffer used for analysis)"
- Users can verify transcript is actually being captured

## Testing Instructions

### 1. Start the system

```bash
# Terminal 1: Backend
python -m backend.main

# Terminal 2: Frontend
cd frontend
npm run dev
```

### 2. Start audio capture

- Click "Start Audio"
- Wait for transcript to start appearing

### 3. Check transcript buffer stats

- In Transcript panel, click "🔍 Stats"
- Verify:
  - Total final events increasing
  - Duration increasing over time
  - Earliest/latest timestamps updating

### 4. Run analysis with debug enabled

- Choose any tool (e.g., Socratic Question)
- Click "🔍 Debug" button
- Select lookback (try 10 minutes)
- Click "Run"
- Check debug panel:
  - Buffer: X final events
  - Buffer duration: Y minutes
  - Window events: Z
  - Tokens: N (compressed/uncompressed)

### 5. Check backend logs

Backend console should show:
```
[ANALYZE/SOCRATIC] === Starting Analysis ===
[ANALYZE/SOCRATIC] Requested lookback: 10.0m, Speaker filter: None
[ANALYZE/SOCRATIC] Transcript buffer size: 150 events
[TRANSCRIPT_WINDOW] Buffer: 150 total events, 120 final events
[TRANSCRIPT_WINDOW] Buffer time range: 8.50 minutes
[TRANSCRIPT_WINDOW] Requested lookback: 10.0m, Actual: 8.50m
[TRANSCRIPT_WINDOW] Speaker filter: All
[TRANSCRIPT_WINDOW] Extracted 120 events
[TRANSCRIPT_WINDOW] First line: [A] Hello, this is a test...
[TRANSCRIPT_WINDOW] Last line: [B] That's an interesting point...
[COMPRESS] Input: 120 events, 2400 tokens
[COMPRESS] Compressed to 1180 tokens (kept 4 + 10 events)
[ANALYZE/SOCRATIC] Running LLM analysis on 120 events...
[GEMINI] Analysis request sent, model=gemini-2.0-flash, transcript_length=3200
[GEMINI] Response received, elapsed=2.3s
[ANALYZE/SOCRATIC] Analysis complete: {...}
[ANALYZE/SOCRATIC] === Analysis Complete ===
```

### 6. Test edge cases

**Empty buffer:**
- Start audio, immediately run analysis
- Should see: "No transcript recorded yet. Wait for speech to be transcribed."

**Insufficient duration:**
- Run for 2 minutes, request 10-minute lookback
- Should see: "Only 2.0 minutes of transcript available. Try shorter lookback or wait for more speech."

**Speaker filter with no matching events:**
- If only Speaker A has spoken, filter by Speaker B
- Should see: "No transcript from Speaker B in selected window. Try 'All speakers' or wait for more speech."

## Acceptance Criteria ✅

- [x] After 10 minutes of audio, 10-minute lookback produces non-empty `window_events` and tools generate results
- [x] UI displays only last 100 lines but analysis uses full buffered transcript (up to 30 minutes via 2000-event buffer)
- [x] If requested lookback > available duration, uses maximum available and explains in error message
- [x] Tool outputs don't default to "No X found" when window is empty; they explain the real reason
- [x] Debug metadata appears in responses and optional UI debug displays
- [x] Browser console logs show full request/response flow
- [x] Backend logs show detailed window extraction and compression info

## Additional Improvements

### Speaker Labeling

- UI consistently shows: "A = Mic (you) | B = Loopback (system audio)"
- Tools display speaker labels clearly: "Speaker A (Mic)" or "Speaker B (Loopback)"

### Mic Bleed Resilience

- Tools analyze whatever transcript is available, regardless of speaker similarity
- If both speakers contain similar content (mic bleed), analysis still runs
- No requirement for distinct speakers

### Error Message Quality

All error messages now explain:
1. What went wrong
2. What the current state is (e.g., "2.0 minutes available")
3. What action to take (e.g., "Try shorter lookback" or "Wait for more speech")

## Files Changed

### Backend
- `backend/transcript_utils.py` - Enhanced window extraction and compression with metadata
- `backend/main.py` - Refactored endpoints, increased buffer, added comprehensive logging
- `backend/llm_provider.py` - Improved empty transcript handling for both Gemini and Mock providers

### Frontend
- `frontend/src/types.ts` - Added AnalysisMeta interface, updated AnalysisResult
- `frontend/src/components/ToolPanel.tsx` - Added debug toggle and metadata display
- `frontend/src/components/TranscriptPanel.tsx` - Added buffer stats display

## Future Enhancements

1. **Persistent transcript storage**: Save transcript to disk for analysis after restart
2. **Transcript export**: Allow user to download transcript as JSON or text
3. **Time range selector**: Let user select specific time range instead of just lookback
4. **Transcript search**: Find specific text in transcript buffer
5. **Speaker identification**: Auto-detect speakers beyond A/B (e.g., multiple participants)
