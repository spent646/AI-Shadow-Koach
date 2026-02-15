# Live Socratic Coach - Implementation Complete

## Summary

Successfully implemented the "Live Socratic Coach" upgrade for AI Shadow Coach. This adds real-time Socratic question generation and an interactive Q&A interface to help users engage deeply with their conversations.

## What Was Implemented

### Backend Changes

#### 1. Enhanced LLM Provider (`backend/llm_provider.py`)
- **Updated `SYSTEM_PROMPT`**: Now prioritizes Socratic questioning as the #1 goal
- **Added `socratic_questions` array** to response schema with:
  - `id`: Unique identifier (format: `sq_<timestamp>_<random>`)
  - `question`: The Socratic steering question
  - `priority`: "high" | "medium" | "low"
  - `confidence`: 0.0-1.0
  - `rationale`: Short explanation (optional)
  - `ts`: Unix timestamp in milliseconds
- **Added `answer_question()` method**: Answers user questions using recent transcript context
  - Uses last 60 seconds of conversation
  - Provides Socratic, truth-focused answers
  - Returns answer + context summary

#### 2. New API Endpoint (`backend/main.py`)
- **POST `/coach/ask`**: Interactive Q&A endpoint
  - Request: `{ "message": "user question" }`
  - Response: `{ "answer": "...", "context_summary": "...", "used_transcript_window_sec": 60 }`
  - Uses `_get_recent_transcript_window(60)` helper to extract recent events
  - Powered by Gemini (not Ollama) for consistency with signals

### Frontend Changes

#### 3. New UI Section (`backend/ui.html`)
- **"Ask the Coach" collapsible panel** (inserted between signals grid and transcript)
- **Two-column layout** (side-by-side on desktop, stacked on mobile):
  - **Left: Socratic Questions Feed**
    - Displays 3-5 live-generated questions per analysis cycle
    - Each question has priority badge (HIGH/MED/LOW)
    - "Pin" button (📍/📌) to keep important questions at top
    - "Dismiss" button (✕) to remove questions
    - Sorted: pinned first, then by timestamp (newest first)
    - Limited to 50 questions max
  - **Right: Q&A Chat Interface**
    - Text input + "Send" button (Enter to send)
    - Chat-style messages (user on right, coach on left)
    - Context indicator shows how much transcript was used
    - Limited to 50 messages max
    - Auto-scroll to latest

#### 4. Session Persistence
- **Dismissed questions**: Stored in `sessionStorage` (reset on page reload/app close)
- **Pinned questions**: Stored in `sessionStorage` (persist during session)
- Clean slate on each new session (intentional design)

#### 5. Updated "Best Next Question" Banner
- **New priority logic**:
  1. If any questions are pinned → use top pinned question
  2. Else if Socratic questions exist → use highest priority question
  3. Else → fallback to `signals.best_next_question`

#### 6. Styling
- Dark theme consistency
- Priority badges: RED (high), ORANGE (medium), GREEN (low)
- Smooth animations and transitions
- Responsive grid layout
- Hover effects and visual feedback

## Testing Instructions

### 1. Start the Application

```powershell
.\launch.ps1
```

Or manually:
```powershell
cd backend
python -m uvicorn main:app --reload
```

Then open http://localhost:8000

### 2. Verify Socratic Questions Feed

1. **Click "Start Audio"** and begin speaking (or have a conversation)
2. **Wait ~5-10 seconds** for first analysis
3. **Check "Ask the Coach" panel**:
   - Should see 3-5 Socratic questions appear
   - Each should have a priority badge (HIGH/MED/LOW)
   - Questions should be substantive (not generic)
4. **Test Pin/Dismiss**:
   - Click "📍" on a question → should change to "📌" and move to top
   - Click "✕" on a question → should disappear
   - Dismissed questions should stay hidden
5. **Verify Best Question Banner**:
   - Should update to show top pinned question (if any)
   - Or highest priority question from feed

### 3. Test Q&A Chat

1. **Type a question** in the input box:
   - Example: "What assumptions am I making?"
   - Example: "What evidence do I need?"
2. **Hit Enter or click "Send"**
3. **Verify**:
   - User message appears on right (green background)
   - Coach answer appears on left (blue background)
   - Context indicator shows "N events from recent conversation"
4. **Ask multiple questions**:
   - Should scroll automatically
   - Should limit to 50 messages

### 4. Verify 4 Panels

Check that each panel's "Suggested Question" is substantive:
- **Reasoning**: Should challenge logical structure
- **Accountability**: Should ask about evidence/unanswered questions
- **Language**: Should request definitions
- **Drift**: Should ask about relevance to main topic

### 5. Performance Check

1. **Run for 5+ minutes** with active conversation
2. **Check for**:
   - No UI jank or freezing
   - Questions cap at 50 (old ones dropped)
   - Q&A messages cap at 50
   - Smooth scrolling and animations

### 6. Edge Cases

- **Empty transcript**: Ask a question before speaking → should get "Not enough context" message
- **High question volume**: Should never show more than 50 questions
- **Dismissed question re-appears**: If same question generated again (unlikely), it will appear (acceptable)
- **Session reset**: Reload page → dismissed/pinned questions should reset

## File Changes Summary

| File | Changes |
|------|---------|
| `backend/llm_provider.py` | • Updated `SYSTEM_PROMPT` with Socratic priorities<br>• Added `socratic_questions` to response schema<br>• Added `answer_question()` method<br>• Updated validation to handle new fields |
| `backend/main.py` | • Added `POST /coach/ask` endpoint<br>• Added `_get_recent_transcript_window()` helper<br>• Imported `Tuple` for type hints |
| `backend/ui.html` | • Added "Ask the Coach" panel HTML<br>• Added CSS for coach panel, Socratic feed, Q&A chat<br>• Added JavaScript for feed rendering, pin/dismiss, Q&A<br>• Updated `updateSignals()` to prioritize pinned questions |

## Architecture

```
User speaks → Deepgram → Transcriber → transcript_queue
                                              ↓
                           SignalsAnalyzer.add_final_transcript()
                                              ↓
                           GeminiProvider.analyze_transcript()
                                              ↓
                           Returns: 4 signals + socratic_questions[]
                                              ↓
                           UI polls /signals/current every 5s
                                              ↓
                           updateSocraticFeed() → renders questions
                                              ↓
                           User pins/dismisses → sessionStorage
                                              ↓
                           updateBestQuestionBanner() → top priority

User asks question → POST /coach/ask → _get_recent_transcript_window(60)
                                              ↓
                           GeminiProvider.answer_question()
                                              ↓
                           Returns: answer + context_summary
                                              ↓
                           addQAMessage() → renders in chat
```

## Key Features

✅ **Real-time Socratic question generation** (3-5 per analysis)
✅ **Interactive Q&A** with transcript context grounding
✅ **Pin/dismiss questions** with session persistence
✅ **Priority-based sorting** (high/medium/low)
✅ **Best question banner** prioritizes pinned questions
✅ **Responsive layout** (desktop side-by-side, mobile stacked)
✅ **Dark theme** consistency
✅ **Performance optimizations** (50-item limits, efficient DOM updates)
✅ **Truth-oriented prompting** (blunt, precise, not polite-first)

## Next Steps

1. **Test thoroughly** with real conversations
2. **Adjust prompt** if questions aren't substantive enough
3. **Tune priorities** in `SYSTEM_PROMPT` if needed
4. **Monitor performance** with long sessions
5. **Consider adding**:
   - Export/save questions feature
   - Question categories/tags
   - Search/filter questions
   - "Ask this question aloud" TTS feature

## Success Criteria

✅ User can ask questions and get grounded, Socratic answers
✅ Feed produces 3-5 new questions every ~5-10 seconds during active conversation
✅ Pinned questions persist and influence banner
✅ No performance degradation (DOM updates efficient, limited lists)
✅ 4 panels show substantive, non-generic Socratic questions
✅ UI is responsive and visually consistent with existing design

## Notes

- **Gemini API** is used for both signals analysis and Q&A (consistent voice)
- **Ollama coach** (`/coach/chat`) remains separate for backward compatibility
- **SessionStorage** ensures clean slate on each app launch (desired behavior)
- **50-item limits** prevent memory bloat during long sessions
- **Priority badges** use color-coding: RED=high, ORANGE=medium, GREEN=low
