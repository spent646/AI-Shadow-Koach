"""FastAPI backend for AI Shadow Coach v1."""

import asyncio
import json
import queue
import time
from pathlib import Path
from queue import Queue
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel

from backend.audio_engine import AudioEngine
from backend.coach import Coach
from backend.config import Config
from backend.llm_provider import GeminiProvider
from backend.models import TranscriptEvent
from backend.signals_analyzer import SignalsAnalyzer
from backend.transcriber import DeepgramTranscriber

# Load environment variables from project root .env file
project_root = Path(__file__).parent.parent
env_path = project_root / ".env"
if env_path.exists():
    load_dotenv(env_path)
    print(f"[MAIN] Loaded environment variables from {env_path}")
else:
    load_dotenv()  # Try default .env discovery
    print("[MAIN] Using default .env file discovery")

# Validate configuration on startup
print("\n" + "=" * 60)
print("AI SHADOW COACH - STARTUP")
print("=" * 60)

# Print dependency versions
try:
    import importlib.metadata
    import fastapi
    import starlette
    import google.genai
    
    print("\nDEPENDENCY VERSIONS:")
    print(f"  fastapi:      {fastapi.__version__}")
    print(f"  starlette:    {starlette.__version__}")
    # anyio doesn't have __version__ in 4.x, use importlib.metadata
    try:
        anyio_version = importlib.metadata.version("anyio")
    except Exception:
        anyio_version = "unknown"
    print(f"  anyio:        {anyio_version}")
    print(f"  google-genai: {google.genai.__version__}")
    print()
except Exception as e:
    print(f"\nWarning: Could not read all dependency versions: {e}\n")

Config.print_config()

validation_issues = Config.validate(strict=False)
if validation_issues:
    print("\n⚠️  CONFIGURATION WARNINGS:")
    for issue in validation_issues:
        print(f"  - {issue}")
    print()

app = FastAPI(title="AI Shadow Coach v1")

# CORS for local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global state
audio_engine = AudioEngine()
transcriber: Optional[DeepgramTranscriber] = None
coach = Coach()

# Initialize LLM provider based on config
if Config.LLM_PROVIDER == "mock":
    from backend.llm_provider import MockLLMProvider

    llm_provider = MockLLMProvider()
    print("[MAIN] Using MOCK LLM provider for testing")
elif Config.LLM_PROVIDER == "gemini":
    llm_provider = GeminiProvider()
    print("[MAIN] Using Gemini LLM provider")
else:
    # Default to Gemini for backward compatibility
    llm_provider = GeminiProvider()
    print("[MAIN] Using Gemini LLM provider (default)")

signals_analyzer = SignalsAnalyzer(
    llm_provider=llm_provider,
    cooldown_seconds=Config.ANALYSIS_COOLDOWN_SECONDS,
    min_new_lines=Config.ANALYSIS_MIN_NEW_LINES,
)

transcript_queue = Queue()  # Thread-safe queue for transcript events


# Request models
class ChatRequest(BaseModel):
    message: str


# Transcript event callback
def on_transcript_event(stream: str, text: str, is_final: bool):
    """Callback when transcript event occurs."""
    event = TranscriptEvent(ts=time.time(), stream=stream, text=text, is_final=is_final)
    transcript_queue.put(event)

    # Log with appropriate prefix
    if is_final:
        print(f"[TRANSCRIPT][FINAL] Stream {stream}: {text[:50]}{'...' if len(text) > 50 else ''}")

        # Add to signals analyzer and check if analysis should trigger
        if signals_analyzer.add_final_transcript(event):
            # Trigger analysis in background
            signals_analyzer.analyze_async()
    else:
        print(f"[TRANSCRIPT][INTERIM] Stream {stream}: {text[:30]}{'...' if len(text) > 30 else ''}")


def _get_recent_transcript_window(seconds: int = 60) -> list[TranscriptEvent]:
    """Extract recent transcript events within time window.

    Args:
        seconds: Time window in seconds (default 60)

    Returns:
        List of recent transcript events
    """
    # Get all events from queue into temp list
    temp_queue = []
    while not transcript_queue.empty():
        temp_queue.append(transcript_queue.get())

    # Put them back
    for event in temp_queue:
        transcript_queue.put(event)

    # Filter by time window
    cutoff_time = time.time() - seconds
    return [e for e in temp_queue if e.ts >= cutoff_time]



@app.get("/favicon.ico")
async def favicon():
    """Return empty favicon to prevent 404 errors."""
    return Response(content="", media_type="image/x-icon")


@app.get("/", response_class=HTMLResponse)
async def serve_ui():
    """Serve the main UI page."""
    with open("backend/ui.html", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())


@app.post("/audio/start")
async def audio_start():
    """Start the audio engine."""
    result = audio_engine.start()

    # Initialize transcriber if engine started successfully
    if "status" in result and result["status"] == "started":
        global transcriber
        transcriber = DeepgramTranscriber()

        # Wire up bidirectional references for health monitoring
        audio_engine.set_transcriber(transcriber)
        transcriber.set_audio_engine(audio_engine)

        transcriber.start_stream("A", lambda text, final: on_transcript_event("A", text, final))
        transcriber.start_stream("B", lambda text, final: on_transcript_event("B", text, final))

    return result


@app.post("/audio/stop")
async def audio_stop():
    """Stop the audio engine."""
    global transcriber
    if transcriber:
        transcriber.shutdown()
        transcriber = None

    return audio_engine.stop()


@app.get("/audio/status")
async def audio_status():
    """Get audio engine status."""
    return audio_engine.get_status()


@app.get("/transcript/stream")
async def transcript_stream():
    """Stream transcript events via Server-Sent Events."""

    async def event_generator():
        """Generate SSE events from transcript queue with robust error handling."""
        last_keepalive = time.time()
        keepalive_interval = 10.0  # Send keepalive every 10 seconds

        try:
            while True:
                try:
                    # Get event from queue (non-blocking)
                    try:
                        event = transcript_queue.get(timeout=1.0)
                        if event:
                            # Format as SSE
                            event_dict = event.to_dict()
                            event_json = json.dumps(event_dict)
                            yield f"data: {event_json}\n\n"
                            last_keepalive = time.time()  # Reset keepalive timer
                    except queue.Empty:
                        # No events available - check if keepalive needed
                        current_time = time.time()
                        if current_time - last_keepalive >= keepalive_interval:
                            # Send keepalive comment to prevent proxy timeout
                            yield ": keepalive\n\n"
                            last_keepalive = current_time

                    await asyncio.sleep(0.1)

                except asyncio.CancelledError:
                    # Client disconnected cleanly
                    print("[SSE] Client disconnected (cancelled)")
                    break

                except Exception as inner_e:
                    # Log error but don't crash the stream
                    print(f"[ERROR] transcript stream inner error: {type(inner_e).__name__}: {inner_e}")
                    import traceback

                    traceback.print_exc()
                    # Send keepalive to keep connection alive despite error
                    yield ": error-recovered\n\n"
                    await asyncio.sleep(1.0)

        except asyncio.CancelledError:
            # Client disconnected during outer try
            print("[SSE] Client disconnected (outer cancelled)")
        except Exception as outer_e:
            # Outer exception handler - log and exit gracefully
            print(f"[ERROR] transcript stream outer error: {type(outer_e).__name__}: {outer_e}")
            import traceback

            traceback.print_exc()
        finally:
            print("[SSE] Event generator exiting")

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # Disable buffering for nginx
        },
    )


@app.post("/coach/chat")
async def coach_chat(request: ChatRequest):
    """Send message to coach and get response."""
    # Get recent transcript context (last 20 events)
    recent_events = []
    temp_queue = []
    while not transcript_queue.empty():
        temp_queue.append(transcript_queue.get())
    recent_events = temp_queue[-20:]
    # Put them back
    for event in temp_queue:
        transcript_queue.put(event)

    response_text = coach.chat(request.message, recent_events)

    return {"response": response_text, "history": coach.get_history()}


@app.post("/coach/ask")
async def coach_ask(request: ChatRequest):
    """Answer user's question using recent transcript context."""
    # Get last 60 seconds of transcript
    recent_events = _get_recent_transcript_window(60)

    # Convert TranscriptEvent objects to dicts
    events_dicts = [event.to_dict() for event in recent_events]

    # Use llm_provider to answer
    answer, context_summary = llm_provider.answer_question(question=request.message, transcript_context=events_dicts)

    return {"answer": answer, "context_summary": context_summary, "used_transcript_window_sec": 60}


@app.get("/coach/history")
async def coach_history():
    """Get coach conversation history."""
    return {"history": coach.get_history()}


@app.get("/health")
async def health():
    """Health check endpoint showing system status.

    Returns:
        dict: Health status including audio engine, TCP connections, queue sizes, and transcript age
    """
    try:
        # Get audio engine status
        audio_status = audio_engine.get_status()

        # Get transcriber health
        transcriber_health = {}
        if transcriber:
            with transcriber._lock:
                streams_health = {}
                for stream_label, stream_state in transcriber.streams.items():
                    with stream_state.lock:
                        current_time = time.time()

                        enq_age = (
                            current_time - stream_state.last_enqueued_ts if stream_state.last_enqueued_ts > 0 else None
                        )
                        sent_age = current_time - stream_state.last_sent_ts if stream_state.last_sent_ts > 0 else None
                        transcript_age = (
                            current_time - stream_state.last_transcript_ts
                            if stream_state.last_transcript_ts > 0
                            else None
                        )

                        streams_health[stream_label] = {
                            "active": stream_state.active,
                            "enqueue_age_sec": enq_age,
                            "sent_age_sec": sent_age,
                            "transcript_age_sec": transcript_age,
                            "dropped_packets": stream_state.dropped_packets,
                            "reconnect_count": stream_state.reconnect_count,
                            "audio_enqueued": stream_state.audio_enqueued_count,
                            "audio_sent": stream_state.audio_sent_count,
                            "transcripts_received": stream_state.transcripts_received_count,
                        }

                # Get queue sizes
                queue_sizes = {}
                for stream_label, queue in transcriber.audio_queues.items():
                    queue_sizes[stream_label] = queue.qsize()

                transcriber_health = {"streams": streams_health, "queue_sizes": queue_sizes}

        # Get signals analyzer health
        signals_health = {}
        with signals_analyzer.analysis_lock:
            signals_health = {
                "buffer_size": len(signals_analyzer.transcript_buffer),
                "analysis_in_progress": signals_analyzer.analysis_in_progress,
                "last_analysis_ts": signals_analyzer.last_analysis_timestamp,
                "last_analyzed_index": signals_analyzer.last_analyzed_index,
            }

        # Get transcript queue health
        transcript_queue_size = transcript_queue.qsize()

        return {
            "status": "healthy",
            "timestamp": time.time(),
            "audio_engine": audio_status,
            "transcriber": transcriber_health,
            "signals_analyzer": signals_health,
            "transcript_queue_size": transcript_queue_size,
        }

    except Exception as e:
        print(f"[HEALTH] Error getting health status: {e}")
        import traceback

        traceback.print_exc()
        return {"status": "error", "timestamp": time.time(), "error": str(e)}


@app.get("/signals/current")
async def signals_current():
    """Get current 4 signals analysis."""
    return signals_analyzer.get_current_signals()


@app.post("/signals/refresh")
async def signals_refresh():
    """Force refresh of signals analysis, bypassing cooldown."""
    return signals_analyzer.force_refresh()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000, access_log=False, log_level="warning")
