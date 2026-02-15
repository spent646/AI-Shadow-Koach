# AI Shadow Coach - 4 Signals Socratic Coach

A real-time conversation coaching system that analyzes conversations for reasoning flaws, accountability gaps, loaded language, and topic drift. Powered by Gemini AI with an aggressive Socratic questioning approach.

## What's New: 4 Signals Analysis

The app now provides real-time analysis across 4 key signals:
1. **Reasoning** - Weak inferences, overgeneralizations, logical fallacies
2. **Accountability** - Questions dodged, evasive answers, deflection
3. **Language** - Loaded terms, ambiguous words, undefined jargon
4. **Drift** - Topic shifts, tangents, loss of focus

Each signal includes:
- Severity rating (low/medium/high)
- Specific observations
- Evidence quotes from the transcript
- Targeted Socratic questions
- A "best next question" synthesized across all signals

## Architecture

- **Backend**: Python FastAPI server
- **Audio Engine**: Native C/C++ process (TCP server on ports 17711, 17712)
- **UI**: Single-page web UI with signals-first design
- **Transcription**: Deepgram streaming
- **Analysis**: Gemini 2.0 Flash Exp with structured JSON output
- **Throttling**: Smart cooldown to manage LLM costs

## Quick Start

### 1. Install Python Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure API Keys

Copy the example environment file and add your API keys:

```bash
# Windows
copy env.example .env

# Linux/Mac
cp env.example .env
```

Edit `.env` and add:
- **DEEPGRAM_API_KEY**: Get from https://console.deepgram.com/
- **GEMINI_API_KEY**: Get from https://aistudio.google.com/app/apikey

### 3. Build Audio Engine

```bash
cd engine
mkdir build
cd build
cmake ..
cmake --build .
```

This produces `audio_engine.exe` in `engine/build/`.

### 4. Start Backend

```bash
python -m backend.main
```

Or with uvicorn:

```bash
uvicorn backend.main:app --reload
```

### 5. Open UI

Navigate to http://localhost:8000 in your browser.

### 6. Start Audio & Analyze

1. Click "Start Audio"
2. Begin speaking (or have a conversation)
3. Watch the 4 signal cards update automatically
4. Click "Refresh Signals" for immediate analysis

## Features

### Signals-First UI
- **Best Next Question** prominently displayed at top
- **4 Signal Cards** in 2x2 grid with:
  - Color-coded severity badges
  - Specific observations (bullets)
  - Evidence quotes from transcript
  - Suggested Socratic questions
- **Transcript Panel** collapsible, minimized by default

### Intelligent Throttling
- Analysis triggers only on **final** transcript lines (not interim)
- Cooldown between analyses (default: 5 seconds)
- Minimum new lines threshold (default: 1)
- Observable logging for debugging

### Aggressive Socratic Analysis
- Debate-to-truth style questioning
- Challenges weak reasoning and evasive answers
- Identifies loaded language and topic drift
- Confrontational but constructive

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Serve UI |
| `/audio/start` | POST | Start audio engine |
| `/audio/stop` | POST | Stop audio engine |
| `/audio/status` | GET | Get engine status |
| `/transcript/stream` | GET | SSE stream of transcript events |
| `/signals/current` | GET | Get current 4 signals analysis |
| `/signals/refresh` | POST | Force refresh signals (bypass cooldown) |

## Configuration

Environment variables (in `.env`):

| Variable | Default | Description |
|----------|---------|-------------|
| `DEEPGRAM_API_KEY` | (required) | Deepgram API key for transcription |
| `GEMINI_API_KEY` | (required) | Gemini API key for analysis |
| `GEMINI_MODEL` | `gemini-2.0-flash-exp` | Gemini model to use |
| `ANALYSIS_COOLDOWN_SECONDS` | `5.0` | Minimum seconds between analyses |
| `ANALYSIS_MIN_NEW_LINES` | `1` | Minimum new lines before analysis |

## Testing & Troubleshooting

See [`TESTING_4_SIGNALS.md`](TESTING_4_SIGNALS.md) for:
- Detailed testing scenarios
- Expected log output
- Troubleshooting guide
- Configuration reference

## Implementation Details

See [`IMPLEMENTATION_4_SIGNALS.md`](IMPLEMENTATION_4_SIGNALS.md) for:
- Complete implementation summary
- File-by-file changes
- Architecture flow diagrams
- Success criteria checklist

## Logs & Observability

The system provides comprehensive logging:

```
[TRANSCRIPT][FINAL] Stream A: hello this is a test
[ANALYSIS] Triggered: cooldown expired, 1 new lines
[GEMINI] Request sent, model=gemini-2.0-flash-exp, lines=1
[GEMINI] Response received, confidence=0.75, elapsed=1.2s
[ANALYSIS] Skipped: cooldown active (2.3s remaining)
```

## File Structure

```
backend/
├── __init__.py
├── audio_engine.py       # TCP client for audio engine
├── coach.py              # Legacy Ollama coach (not used)
├── config.py             # Configuration from environment
├── llm_provider.py       # NEW: Gemini provider for analysis
├── main.py               # FastAPI app with signals endpoints
├── models.py             # Data models (TranscriptEvent, etc.)
├── signals_analyzer.py   # NEW: Analysis scheduler with throttling
├── transcriber.py        # Deepgram streaming transcription
└── ui.html               # NEW: Signals-first UI redesign

TESTING_4_SIGNALS.md      # NEW: Comprehensive testing guide
IMPLEMENTATION_4_SIGNALS.md  # NEW: Implementation summary
```

## What Changed

### New Files
- `backend/llm_provider.py` - Gemini integration with JSON mode
- `backend/signals_analyzer.py` - Throttled analysis scheduler
- `TESTING_4_SIGNALS.md` - Testing guide
- `IMPLEMENTATION_4_SIGNALS.md` - Implementation details

### Modified Files
- `backend/main.py` - Added signals endpoints
- `backend/config.py` - Gemini configuration
- `backend/ui.html` - Complete redesign (signals-first)
- `env.example` - Gemini setup
- `requirements.txt` - Added google-generativeai

### Unchanged (Preserved for Stability)
- `backend/audio_engine.py` - TCP client
- `backend/transcriber.py` - Deepgram integration
- `backend/models.py` - Data models
- All audio engine C/C++ code

## Success Criteria

✅ Audio/transcription pipeline unchanged and stable  
✅ Analysis triggers only on final transcript lines  
✅ Throttling enforced (cooldown + min lines)  
✅ Signals-first UI with prominent display  
✅ Gemini integration with structured JSON output  
✅ Aggressive Socratic questioning tone  
✅ Observable logging at every step  
✅ Manual refresh bypasses cooldown  
✅ Graceful error handling  
✅ Comprehensive testing documentation  

## Next Steps

The core 4 Signals system is complete. Optional enhancements:
- WebSocket for real-time signal updates
- Signal history timeline
- Export analysis to PDF/JSON
- Voice output for best next question
- Multi-language support
