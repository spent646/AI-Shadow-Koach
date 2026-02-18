# AI Shadow Coach Frontend

React + TypeScript + Vite frontend for AI Shadow Coach.

## Development

1. Install dependencies:
```bash
npm install
```

2. Start development server:
```bash
npm run dev
```

The frontend will run on `http://localhost:3000` and proxy API requests to the backend on port 8000.

3. Make sure the backend is running:
```bash
# From project root
python -m backend.main
```

## Production Build

Build the frontend for production:
```bash
npm run build
```

The built files will be in the `dist` directory.

## Architecture

- **React 18** with TypeScript
- **Vite** for fast development and building
- **Server-Sent Events (SSE)** for real-time transcript streaming
- **6 Analysis Tools** with button-triggered analysis:
  - Socratic Question
  - Fact-Check Extraction
  - Good Faith Analysis
  - Steelman + Crux Detector
  - Fallacy & Repair
  - What Would Change Your Mind

## Features

- Real-time transcript display (SSE stream)
- On-demand analysis (button-triggered, not continuous)
- Pinned results with copy/delete functionality
- Lookback window selection (1m, 3m, 5m, 10m, 15m)
- Speaker filter (All, A, B)
- Token-optimized requests (max 1200 tokens)
