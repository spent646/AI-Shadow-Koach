# Quick Start: One-Shot Analysis System

## Prerequisites

- Python 3.12+
- Node.js 18+ and npm
- Gemini API key
- Deepgram API key

## Setup

### 1. Install Backend Dependencies

```bash
pip install -r requirements.txt
```

This now includes `tiktoken` for token counting.

### 2. Configure Environment Variables

Create or update `.env` file:

```bash
GEMINI_API_KEY=your_key_here
DEEPGRAM_API_KEY=your_key_here
GEMINI_MODEL=gemini-2.0-flash
LLM_PROVIDER=gemini  # or "mock" for testing
```

### 3. Install Frontend Dependencies

```bash
cd frontend
npm install
```

## Running the System

### Terminal 1: Backend

```bash
python -m backend.main
```

Backend runs on `http://localhost:8000`

### Terminal 2: Frontend

```bash
cd frontend
npm run dev
```

Frontend runs on `http://localhost:3000`

## Using the Analysis Tools

1. **Start Audio Capture**
   - Click "Start Audio" button
   - Transcript will begin streaming in real-time

2. **Run Analysis**
   - Choose a tool (Socratic, Fact-Check, Good Faith, etc.)
   - Select lookback window (1m, 3m, 5m, 10m, 15m)
   - Optionally filter by speaker (A = Mic, B = Loopback)
   - Click "Run"

3. **View Results**
   - Results appear as pinned cards (newest first)
   - Each card shows timestamp and lookback window used
   - Copy JSON with "Copy" button
   - Remove with "✕" button
   - Clear all results with "Clear All"

## 6 Analysis Tools

### 1. Socratic Question
Generates ONE precise question that:
- Exposes assumptions or contradictions
- Tests weak inferences
- Identifies missing definitions
- Reveals hidden premises

**Output**: Question + targets + speaker

### 2. Fact-Check Extraction
Identifies factual claims (not opinions):
- Rates verifiability (High/Medium/Low)
- Suggests verification methods
- Marks unsupported claims

**Output**: List of claims with analysis

### 3. Good Faith Analysis
Evaluates conversational intent:
- Honesty score (0-10) per speaker
- Good faith indicators
- Bad faith indicators (goalpost moving, evasion, etc.)

**Output**: Per-speaker behavioral analysis

### 4. Steelman + Crux
Reconstructs strongest arguments:
- Steelman for each speaker
- Core disagreement (crux)
- Resolution condition

**Output**: Strengthened arguments + path to resolution

### 5. Fallacy & Repair
Identifies logical issues:
- Names the fallacy/tactic
- Quotes problematic line
- Provides neutral repair suggestion

**Output**: Issues with repair guidance

### 6. What Would Change Your Mind
Analyzes belief update mechanics:
- Core claim per speaker
- Key assumption
- Update condition (what would change their mind)
- Test question
- Convergence question

**Output**: Epistemic update analysis

## API Endpoints

### Analysis (Button-Triggered)

```bash
# Run analysis
POST /analyze/{tool}
{
  "lookback_minutes": 3,
  "speaker_filter": "A" | "B" | null
}

# Get results
GET /analyze/{tool}

# Delete result
DELETE /analyze/{tool}/{result_id}

# Clear all results
DELETE /analyze/{tool}
```

### Audio Control

```bash
POST /audio/start   # Start audio engine
POST /audio/stop    # Stop audio engine
GET /audio/status   # Get audio status
```

### Transcript

```bash
GET /transcript/stream   # SSE stream of transcript events
```

## Testing

### Run Tests

```bash
python -m pytest tests/test_new_analysis.py -v
```

### Mock Mode (No API Calls)

Set in `.env`:

```bash
LLM_PROVIDER=mock
```

Mock provider returns realistic test data without calling Gemini API.

## Troubleshooting

### Backend Won't Start

- Check Python version: `python --version` (need 3.12+)
- Install dependencies: `pip install -r requirements.txt`
- Check API keys in `.env`

### Frontend Won't Start

- Check Node version: `node --version` (need 18+)
- Delete `node_modules` and run `npm install` again
- Check port 3000 is available

### No Transcript

- Verify Deepgram API key is set
- Check audio engine started: `GET /audio/status`
- Check browser console for errors

### Analysis Fails

- Verify Gemini API key is set
- Check backend logs for error messages
- Try mock mode: `LLM_PROVIDER=mock`
- Ensure transcript has data (lookback window must have events)

### Results Not Showing

- Check browser console for errors
- Verify backend is running (port 8000)
- Try refreshing the page
- Check network tab for API responses

## Production Deployment

### Build Frontend

```bash
cd frontend
npm run build
```

Static files output to `frontend/dist/`.

### Serve Static Files

Configure backend to serve `frontend/dist/` at `/` or use a reverse proxy (nginx, caddy) to serve static files and proxy API requests.

## Key Differences from Old System

| Feature | Old (4 Signals) | New (6 Tools) |
|---------|----------------|---------------|
| **Triggering** | Continuous (auto) | On-demand (button) |
| **API Calls** | Every ~5 seconds | Only when requested |
| **Cost** | High (continuous) | Low (on-demand) |
| **Results** | Overwritten | Pinned (persistent) |
| **Control** | Automatic | Manual |
| **Tools** | 4 signals | 6 specialized tools |
| **Frontend** | Vanilla JS | React + TypeScript |
| **Lookback** | Fixed (last 100 lines) | User-selectable (1-15m) |
| **Speaker Filter** | None | A, B, or All |

## Tips

- **Start with 3-5 minute lookback**: Balances context and token usage
- **Use speaker filter**: Focus on one speaker for targeted analysis
- **Run multiple tools**: Each provides different insights
- **Keep results**: Compare analysis over time
- **Mock mode for testing**: Develop without API costs

## Support

For issues, see `ONE_SHOT_ANALYSIS_IMPLEMENTATION.md` for detailed architecture notes.
