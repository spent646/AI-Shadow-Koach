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
from backend.llm_provider import get_provider
from backend.models import TranscriptEvent
from backend.results_store import ResultsStore
from backend.transcript_utils import get_transcript_window, compress_transcript_window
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

# Initialize LLM provider
llm_provider = get_provider()
print(f"[MAIN] Using LLM provider: {type(llm_provider).__name__}")

# Initialize results store
results_store = ResultsStore()

# Transcript buffer (bounded deque for transcript history)
from collections import deque
transcript_buffer = deque(maxlen=2000)  # Keep last 2000 final transcripts (~30min at 1 line/sec)

transcript_queue = Queue()  # Thread-safe queue for transcript events


# Request models
class ChatRequest(BaseModel):
    message: str


# Transcript event callback
def on_transcript_event(stream: str, text: str, is_final: bool):
    """Callback when transcript event occurs."""
    event = TranscriptEvent(ts=time.time(), stream=stream, text=text, is_final=is_final)
    transcript_queue.put(event)

    # Add final transcripts to buffer for analysis
    if is_final:
        transcript_buffer.append(event)
        print(f"[TRANSCRIPT][FINAL] Stream {stream}: {text[:50]}{'...' if len(text) > 50 else ''}")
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
    """Serve the main UI page (React frontend in production, redirects to dev server in dev)."""
    # In production, serve the built React app
    # For development, the React app runs on port 3000 via Vite
    return HTMLResponse(content="""
    <!DOCTYPE html>
    <html>
      <head>
        <title>AI Shadow Coach</title>
      </head>
      <body>
        <h1>AI Shadow Coach Backend</h1>
        <p>The backend is running on port 8000.</p>
        <p>For development: Start the React frontend with <code>npm run dev</code> in the frontend directory (port 3000).</p>
        <p>For production: Build the frontend with <code>npm run build</code> and serve the dist folder.</p>
      </body>
    </html>
    """)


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
    """Get audio engine status including speech tracking."""
    status = audio_engine.get_status()
    
    # Add speech tracking from transcriber if available
    if transcriber and hasattr(transcriber, 'streams'):
        speech_status = {}
        current_time = time.time()
        
        for stream_label in ['A', 'B']:
            stream_state = transcriber.streams.get(stream_label)
            if stream_state:
                with stream_state.lock:
                    speech_age = current_time - stream_state.last_speech_ts if stream_state.last_speech_ts > 0 else 999.0
                    total_frames = stream_state.audio_enqueued_count
                    silence_ratio = stream_state.silent_frame_count / total_frames if total_frames > 0 else 0.0
                    
                    speech_status[stream_label] = {
                        'last_speech_age_seconds': speech_age,
                        'silence_ratio': silence_ratio,
                        'mic_silent': speech_age > 60.0,  # Silent for more than 60 seconds
                        'speech_rms_threshold': stream_state.speech_rms_threshold,
                    }
        
        if speech_status:
            status['speech_tracking'] = speech_status
    
    return status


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




# Request models for analysis
class AnalysisRequest(BaseModel):
    lookback_minutes: float
    speaker_filter: Optional[str] = None  # "A", "B", or None


def _handle_analysis_request(
    tool_name: str,
    request: AnalysisRequest,
    analyze_func,
) -> dict:
    """Common handler for analysis requests with full instrumentation.
    
    Args:
        tool_name: Name of the analysis tool
        request: Analysis request parameters
        analyze_func: LLM provider analysis function to call
        
    Returns:
        Response dict with result and metadata
    """
    try:
        print(f"\n[ANALYZE/{tool_name.upper()}] === Starting Analysis ===")
        print(f"[ANALYZE/{tool_name.upper()}] Requested lookback: {request.lookback_minutes}m, Speaker filter: {request.speaker_filter}")
        print(f"[ANALYZE/{tool_name.upper()}] Transcript buffer size: {len(transcript_buffer)} events")
        
        # Get transcript window
        window, window_meta = get_transcript_window(
            list(transcript_buffer),
            request.lookback_minutes,
            request.speaker_filter
        )
        
        if not window:
            error_msg = "No transcript available in selected window"
            if window_meta["final_events_in_buffer"] == 0:
                error_msg = "No transcript recorded yet. Wait for speech to be transcribed."
            elif window_meta["final_events_in_buffer"] > 0:
                buffer_duration = (window_meta["latest_ts"] - window_meta["earliest_ts"]) / 60.0
                if buffer_duration < request.lookback_minutes:
                    error_msg = f"Only {buffer_duration:.1f} minutes of transcript available. Try shorter lookback or wait for more speech."
                elif request.speaker_filter:
                    error_msg = f"No transcript from Speaker {request.speaker_filter} in selected window. Try 'All speakers' or wait for more speech."
            print(f"[ANALYZE/{tool_name.upper()}] ERROR: {error_msg}")
            return {"error": error_msg, "meta": window_meta}
        
        # Compress transcript
        compressed, compress_meta = compress_transcript_window(window)
        
        # Run analysis
        print(f"[ANALYZE/{tool_name.upper()}] Running LLM analysis on {len(window)} events...")
        result = analyze_func(compressed)
        print(f"[ANALYZE/{tool_name.upper()}] Analysis complete: {result}")
        
        # Store result
        result_id = results_store.add_result(
            tool_name,
            request.lookback_minutes,
            request.speaker_filter,
            result
        )
        
        # Build response with metadata
        response = {
            "id": result_id,
            "tool": tool_name,
            "timestamp": time.time(),
            "lookback_minutes": request.lookback_minutes,
            "result": result,
            "meta": {
                **window_meta,
                **compress_meta,
            }
        }
        
        print(f"[ANALYZE/{tool_name.upper()}] === Analysis Complete ===\n")
        return response
    except Exception as e:
        print(f"[ANALYZE/{tool_name.upper()}] EXCEPTION: {e}")
        import traceback
        traceback.print_exc()
        return {"error": str(e), "timestamp": time.time()}


# Analysis tool endpoints
@app.post("/analyze/socratic")
async def analyze_socratic(request: AnalysisRequest):
    """Generate one Socratic question from transcript window."""
    return _handle_analysis_request("socratic", request, llm_provider.analyze_socratic)


@app.post("/analyze/factcheck")
async def analyze_factcheck(request: AnalysisRequest):
    """Extract and analyze factual claims from transcript window."""
    return _handle_analysis_request("factcheck", request, llm_provider.analyze_factcheck)


@app.post("/analyze/goodfaith")
async def analyze_goodfaith(request: AnalysisRequest):
    """Analyze conversational good faith from transcript window."""
    return _handle_analysis_request("goodfaith", request, llm_provider.analyze_goodfaith)


@app.post("/analyze/steelman")
async def analyze_steelman(request: AnalysisRequest):
    """Generate steelman arguments and identify crux from transcript window."""
    return _handle_analysis_request("steelman", request, llm_provider.analyze_steelman)


@app.post("/analyze/fallacy")
async def analyze_fallacy(request: AnalysisRequest):
    """Identify logical fallacies from transcript window."""
    return _handle_analysis_request("fallacy", request, llm_provider.analyze_fallacy)


@app.post("/analyze/changemind")
async def analyze_changemind(request: AnalysisRequest):
    """Analyze belief update conditions from transcript window."""
    return _handle_analysis_request("changemind", request, llm_provider.analyze_changemind)


# Result management endpoints
@app.get("/analyze/{tool}")
async def get_tool_results(tool: str):
    """Get all results for a specific tool."""
    try:
        results = results_store.get_results(tool)
        return {"tool": tool, "results": results}
    except ValueError as e:
        return {"error": str(e)}, 400


@app.delete("/analyze/{tool}/{result_id}")
async def delete_result(tool: str, result_id: str):
    """Delete a specific result."""
    try:
        success = results_store.delete_result(tool, result_id)
        if success:
            return {"success": True, "tool": tool, "result_id": result_id}
        else:
            return {"error": "Result not found"}, 404
    except ValueError as e:
        return {"error": str(e)}, 400


@app.delete("/analyze/{tool}")
async def clear_tool_results(tool: str):
    """Clear all results for a specific tool."""
    try:
        count = results_store.clear_tool(tool)
        return {"success": True, "tool": tool, "cleared": count}
    except ValueError as e:
        return {"error": str(e)}, 400


@app.get("/signals/current")
async def signals_current():
    """Get current 4 signals analysis (DEPRECATED - kept for backwards compatibility)."""
    return {"error": "This endpoint has been replaced with /analyze/* endpoints"}


@app.post("/signals/refresh")
async def signals_refresh():
    """Force refresh of signals analysis (DEPRECATED)."""
    return {"error": "This endpoint has been replaced with /analyze/* endpoints"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000, access_log=False, log_level="warning")
