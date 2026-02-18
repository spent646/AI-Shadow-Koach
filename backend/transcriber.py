"""Transcriber abstraction for audio-to-text conversion."""

import faulthandler
import os
import queue
import sys
import threading
import time
import uuid
from abc import ABC, abstractmethod
from typing import Callable, Optional


class StreamState:
    """Per-stream state container to avoid late-binding bugs and ensure single worker."""

    def __init__(self, stream_label: str, callback: Callable[[str, bool], None]):
        self.stream_label = stream_label
        self.callback = callback
        self.active = True
        self.connection = None
        self.client = None
        self.connection_closed = False  # Deprecated: use closed_event instead
        self.closed_event = threading.Event()  # NEW: Lock-free connection closed signal
        self.options = None
        self.worker_thread = None  # Guard: only ONE worker thread per stream
        self.worker_id = str(uuid.uuid4())[:8]  # Unique ID for this worker
        self.lock = threading.Lock()  # NEW: Per-stream lock for state access
        self.generation = 0  # NEW: Prevents zombie reconnects after stop_stream()

        # Health monitoring (Step 2)
        self.last_enqueued_ts = 0.0  # Last time audio was enqueued
        self.last_sent_ts = 0.0  # Last time audio was sent to Deepgram
        self.dropped_packets = 0  # Count of dropped packets due to queue full
        self.reconnect_count = 0  # Count of reconnections
        self.last_health_log_ts = 0.0  # Last time health was logged (rate limiting)

        # Explicit stop event for clean shutdown (Step 2)
        self.stop_event = threading.Event()  # Set when worker should exit

        # NEW: Counters for diagnostics (Requirement 1)
        self.audio_enqueued_count = 0  # Total audio packets enqueued
        self.audio_dequeued_count = 0  # Total audio packets dequeued from queue
        self.audio_sent_count = 0  # Total audio packets successfully sent to Deepgram
        self.transcripts_received_count = 0  # Total transcripts received (final + interim)
        self.last_transcript_ts = 0.0  # Last time we received ANY transcript

        # NEW: Watchdog state (Requirement 4)
        self.high_qsize_start_ts = 0.0  # When queue size first went above threshold
        
        # Speech activity tracking (VAD-gated stall detection)
        self.last_speech_ts = 0.0  # Last time speech was detected (RMS > threshold)
        self.silent_frame_count = 0  # Count of consecutive silent frames
        self.speech_rms_threshold = float(os.getenv("SPEECH_RMS_THRESHOLD", "70"))  # Configurable threshold


class Transcriber(ABC):
    """Abstract interface for transcription providers."""

    @abstractmethod
    def start_stream(self, stream_label: str, on_transcript: Callable[[str, bool], None]):
        """Start streaming transcription for a stream.

        Args:
            stream_label: "A" (mic) or "B" (loopback)
            on_transcript: Callback(text: str, is_final: bool) -> None
        """
        pass

    @abstractmethod
    def send_audio(self, stream_label: str, audio_data: bytes):
        """Send audio data to the transcriber."""
        pass

    @abstractmethod
    def stop_stream(self, stream_label: str):
        """Stop transcription for a stream."""
        pass

    @abstractmethod
    def shutdown(self):
        """Shutdown all streams and cleanup."""
        pass


class DeepgramTranscriber(Transcriber):
    """Deepgram streaming transcription implementation."""

    def __init__(self, api_key: Optional[str] = None):
        if api_key is None:
            from backend.config import Config

            api_key = Config.get_deepgram_key()
        self.api_key = api_key
        self.streams = {}  # stream_label -> StreamState object
        self.audio_queues = {}  # stream_label -> queue for audio data
        self._lock = threading.Lock()
        self.audio_engine = None  # Reference to AudioEngine for rx_age tracking

        # Enable faulthandler for crash dumps (always on)
        # Periodic thread dumps only enabled if FAULTHANDLER_DEBUG is set
        try:
            faulthandler.enable()

            # Only enable periodic dumps when explicitly debugging
            if Config.FAULTHANDLER_DEBUG:
                faulthandler.dump_traceback_later(30, repeat=True, file=sys.stderr)
                print("[TRANSCRIBER] Faulthandler enabled: crash dumps + thread dumps every 30s (DEBUG mode)")
            else:
                print(
                    "[TRANSCRIBER] Faulthandler enabled: crash dumps only (set FAULTHANDLER_DEBUG=1 for periodic thread dumps)"
                )
        except Exception as e:
            print(f"[TRANSCRIBER] Warning: Could not enable faulthandler: {e}")

        # Try to import Deepgram SDK
        try:
            from deepgram import DeepgramClient, LiveOptions, LiveTranscriptionEvents

            self.deepgram_available = True
            self.DeepgramClient = DeepgramClient
            self.LiveTranscriptionEvents = LiveTranscriptionEvents
            self.LiveOptions = LiveOptions
        except ImportError:
            self.deepgram_available = False
            print("Warning: deepgram-sdk not installed. Install with: pip install deepgram-sdk")
            print("For now, using placeholder transcription.")

    def set_audio_engine(self, audio_engine):
        """Set reference to AudioEngine for health monitoring (rx_age tracking)."""
        self.audio_engine = audio_engine

    def _reconnect_stream(self, stream_state: StreamState, on_message, on_error, on_close):
        """Handles closing the old connection and establishing a new one.
        CRITICAL: This only swaps the connection, NEVER spawns a new worker thread.
        Uses per-stream lock and generation guard to prevent zombie reconnects.
        """
        stream_label = stream_state.stream_label
        worker_id = stream_state.worker_id
        print(f"[STREAM-{stream_label}][W-{worker_id}] Reconnect: closing old connection and creating new one")

        # Read current generation and get old connection under per-stream lock
        with stream_state.lock:
            current_generation = stream_state.generation
            old_conn = stream_state.connection
            is_active = stream_state.active

        # Check if stream was stopped
        if not is_active:
            print(f"[STREAM-{stream_label}][W-{worker_id}] Reconnect: stream not active, aborting")
            return None, None

        # Close old connection OUTSIDE lock (blocking I/O)
        if old_conn:
            try:
                old_conn.finish()
            except Exception as e:
                print(f"[STREAM-{stream_label}][W-{worker_id}] Reconnect: error closing old connection: {e}")

        # Create new connection OUTSIDE lock (blocking I/O)
        try:
            # Try to use SDK built-in keepalive (SDK 3.x+)
            try:
                from deepgram import DeepgramClientOptions

                config = DeepgramClientOptions(options={"keepalive": "true"})
                new_client = self.DeepgramClient(self.api_key, config)
                print(f"[STREAM-{stream_label}][W-{worker_id}] Reconnect: using SDK built-in keepalive")
            except Exception as e:
                # Fallback: no config
                print(
                    f"[STREAM-{stream_label}][W-{worker_id}] Reconnect: SDK keepalive not available, using fallback: {e}"
                )
                new_client = self.DeepgramClient(self.api_key)

            new_connection = new_client.listen.websocket.v("1")

            new_connection.on(self.LiveTranscriptionEvents.Transcript, on_message)
            new_connection.on(self.LiveTranscriptionEvents.Error, on_error)
            new_connection.on(self.LiveTranscriptionEvents.Close, on_close)

            if new_connection.start(stream_state.options) is False:
                print(f"[STREAM-{stream_label}][W-{worker_id}] Reconnect: failed to start new connection")
                return None, None

            # Swap connection under per-stream lock with generation guard
            with stream_state.lock:
                # Check if stream was stopped or generation changed during reconnection
                if not stream_state.active or stream_state.generation != current_generation:
                    print(
                        f"[STREAM-{stream_label}][W-{worker_id}] Reconnect: stream state changed during reconnection (active={stream_state.active}, gen={stream_state.generation} vs {current_generation}), closing new connection"
                    )
                    # Close the new connection we just created
                    try:
                        new_connection.finish()
                    except Exception as e:
                        print(f"[STREAM-{stream_label}][W-{worker_id}] Error closing new connection: {e}")
                    return None, None

                # Safe to swap: stream still active and generation matches
                stream_state.connection = new_connection
                stream_state.client = new_client
                stream_state.connection_closed = False  # For backward compat
                stream_state.closed_event.clear()  # Clear event flag
                stream_state.reconnect_count += 1  # Track reconnections for health monitoring
                print(
                    f"[STREAM-{stream_label}][W-{worker_id}] Reconnect: SUCCESS (connection swapped, total reconnects: {stream_state.reconnect_count})"
                )
                return new_connection, new_client
        except Exception as e:
            print(f"[STREAM-{stream_label}][W-{worker_id}] Reconnect: exception: {e}")
            import traceback

            traceback.print_exc()
            return None, None

    def start_stream(self, stream_label: str, on_transcript: Callable[[str, bool], None]):
        """Start Deepgram streaming for a stream."""
        with self._lock:
            # Create StreamState with unique worker_id
            stream_state = StreamState(stream_label, on_transcript)
            self.streams[stream_label] = stream_state
            # Bounded queue: 50 packets/sec * 3 seconds = 150 packets max
            # Prevents memory growth if Deepgram send is slower than capture
            self.audio_queues[stream_label] = queue.Queue(maxsize=150)
            print(
                f"[STREAM-{stream_label}][W-{stream_state.worker_id}] Stream state created (bounded queue maxsize=150)"
            )

        if self.deepgram_available and self.api_key:
            # Start Deepgram live transcription (this will spawn exactly ONE worker)
            self._start_deepgram_stream(stream_label)
        else:
            # Use placeholder/test mode - start a minimal worker thread
            print(f"[STREAM-{stream_label}] Starting placeholder transcription")
            self._start_placeholder_stream(stream_label)

    def _start_deepgram_stream(self, stream_label: str):
        """Start actual Deepgram live transcription stream.
        CRITICAL: This method must spawn exactly ONE worker thread per stream.
        """
        # Get stream state under lock
        with self._lock:
            stream_state = self.streams.get(stream_label)
            if not stream_state:
                print(f"[STREAM-{stream_label}] ERROR: Stream state not found in _start_deepgram_stream")
                return

            # GUARD: Check if worker already exists
            if stream_state.worker_thread is not None:
                print(
                    f"[STREAM-{stream_label}][W-{stream_state.worker_id}] ERROR: Worker thread already exists! Not spawning duplicate."
                )
                return

        # Capture stream_state in closure to avoid late-binding bugs
        # This ensures each callback has the correct stream reference
        captured_stream_state = stream_state

        try:
            # Create callback functions that capture stream_state (not stream_label!)
            def on_message(*args, **kwargs):
                result = kwargs.get("result")
                if result and result.channel and result.channel.alternatives:
                    sentence = result.channel.alternatives[0].transcript
                    if sentence:
                        is_final = result.is_final
                        # CRITICAL FIX: Check active and get callback UNDER lock, then call OUTSIDE lock
                        # This prevents deadlock when callback acquires other locks
                        with captured_stream_state.lock:
                            if not captured_stream_state.active:
                                return
                            callback_ref = captured_stream_state.callback
                            # Update counters while we have the lock
                            captured_stream_state.transcripts_received_count += 1
                            captured_stream_state.last_transcript_ts = time.time()

                        # Call user callback OUTSIDE lock to prevent deadlock
                        try:
                            callback_ref(sentence, is_final)
                        except Exception as e:
                            print(f"[STREAM-{captured_stream_state.stream_label}] Error in user callback: {e}")

            def on_error(*args, **kwargs):
                error = kwargs.get("error")
                print(
                    f"[STREAM-{captured_stream_state.stream_label}][W-{captured_stream_state.worker_id}] Deepgram error callback: {error}"
                )
                # Signal connection closed using lock-free Event
                captured_stream_state.closed_event.set()
                # For backward compatibility, also set boolean flag
                captured_stream_state.connection_closed = True

            def on_close(*args, **kwargs):
                print(
                    f"[STREAM-{captured_stream_state.stream_label}][W-{captured_stream_state.worker_id}] Deepgram connection closed callback"
                )
                # Signal connection closed using lock-free Event
                # NOTE: Do NOT call finish() here - connection is already closed
                captured_stream_state.closed_event.set()
                # For backward compatibility, also set boolean flag
                captured_stream_state.connection_closed = True

            options = self.LiveOptions(
                model="nova-2",
                language="en-US",
                smart_format=True,
                encoding="linear16",
                sample_rate=48000,
                channels=1,
                interim_results=True,
            )

            # Store options in stream state for reconnection
            captured_stream_state.options = options

            # Log Deepgram configuration for diagnostics
            print(
                f"[STREAM-{captured_stream_state.stream_label}][W-{captured_stream_state.worker_id}] Deepgram config:"
            )
            print(f"  model={options.model}")
            print(f"  language={options.language}")
            print(f"  encoding={options.encoding}")
            print(f"  sample_rate={options.sample_rate}")
            print(f"  channels={options.channels}")
            print(f"  interim_results={options.interim_results}")
            print(f"  smart_format={options.smart_format}")

            print(
                f"[STREAM-{captured_stream_state.stream_label}][W-{captured_stream_state.worker_id}] Starting Deepgram live transcription"
            )
            initial_conn, initial_client = self._reconnect_stream(captured_stream_state, on_message, on_error, on_close)
            if not initial_conn:
                print(
                    f"[STREAM-{captured_stream_state.stream_label}][W-{captured_stream_state.worker_id}] Initial connection failed"
                )
                return

            print(
                f"[STREAM-{captured_stream_state.stream_label}][W-{captured_stream_state.worker_id}] Initial connection established successfully"
            )

            # Start thread to send audio from queue
            # CRITICAL: Capture stream_state to avoid late-binding bug
            def send_audio_worker():
                # Use captured_stream_state to ensure correct stream binding
                my_stream_label = captured_stream_state.stream_label
                my_worker_id = captured_stream_state.worker_id

                # Helper: Send audio with timeout protection (Requirement 2)
                def send_with_timeout(conn, data, timeout=1.0):
                    """Send audio to Deepgram with timeout protection.
                    Returns True on success, False on timeout/error.
                    """
                    send_result = [None]  # Use list to capture result from thread
                    send_exception = [None]

                    def do_send():
                        try:
                            conn.send(data)
                            send_result[0] = True
                        except Exception as e:
                            send_exception[0] = e

                    send_thread = threading.Thread(target=do_send, daemon=True)
                    send_thread.start()
                    send_thread.join(timeout=timeout)

                    if send_thread.is_alive():
                        # Thread still running after timeout - blocked!
                        print(
                            f"[STREAM-{my_stream_label}][W-{my_worker_id}] TIMEOUT: conn.send() blocked for >{timeout}s"
                        )
                        return False

                    if send_exception[0]:
                        raise send_exception[0]

                    return send_result[0] is True

                try:
                    consecutive_errors = 0
                    max_errors = 10
                    time.time()
                    last_audio_sent = time.time()
                    print(
                        f"[STREAM-{my_stream_label}][W-{my_worker_id}] === Worker thread STARTED (single instance guaranteed) ==="
                    )

                    iteration_count = 0
                    should_exit = False
                    while not should_exit:
                        iteration_count += 1
                        current_time = time.time()

                        # Worker heartbeat: log every 30 seconds to prove thread is alive (Requirement 1)
                        if iteration_count % 300 == 0:  # 300 iterations * 0.1s = 30s
                            try:
                                # Get audio queue reference
                                with self._lock:
                                    audio_queue_ref = self.audio_queues.get(my_stream_label)
                                qsize = audio_queue_ref.qsize() if audio_queue_ref else 0

                                with captured_stream_state.lock:
                                    enq_count = captured_stream_state.audio_enqueued_count
                                    deq_count = captured_stream_state.audio_dequeued_count
                                    sent_count = captured_stream_state.audio_sent_count
                                    transcript_count = captured_stream_state.transcripts_received_count
                                    conn = captured_stream_state.connection
                                print(
                                    f"[STREAM-{my_stream_label}][W-{my_worker_id}] HEARTBEAT iter={iteration_count} q={qsize} conn={conn is not None} enq={enq_count} deq={deq_count} sent={sent_count} transcripts={transcript_count}"
                                )
                            except Exception as e:
                                print(f"[STREAM-{my_stream_label}][W-{my_worker_id}] HEARTBEAT error: {e}")

                        try:
                            # Health heartbeat: log once per 5 seconds (at top of loop, outside locks)
                            # Rate-limited to exactly 1/5sec per stream to reduce log spam
                            with captured_stream_state.lock:
                                time_since_last_health = current_time - captured_stream_state.last_health_log_ts

                            if time_since_last_health >= 5.0:
                                # Get health metrics under lock atomically
                                with captured_stream_state.lock:
                                    # Double-check after acquiring lock (prevents race)
                                    if current_time - captured_stream_state.last_health_log_ts >= 5.0:
                                        captured_stream_state.last_health_log_ts = current_time
                                        enq_age = (
                                            current_time - captured_stream_state.last_enqueued_ts
                                            if captured_stream_state.last_enqueued_ts > 0
                                            else 999.9
                                        )
                                        sent_age = (
                                            current_time - captured_stream_state.last_sent_ts
                                            if captured_stream_state.last_sent_ts > 0
                                            else 999.9
                                        )
                                        transcript_age = (
                                            current_time - captured_stream_state.last_transcript_ts
                                            if captured_stream_state.last_transcript_ts > 0
                                            else 999.9
                                        )
                                        dropped = captured_stream_state.dropped_packets
                                        reconn = captured_stream_state.reconnect_count
                                        enq_count = captured_stream_state.audio_enqueued_count
                                        sent_count = captured_stream_state.audio_sent_count
                                        transcript_count = captured_stream_state.transcripts_received_count
                                        should_log = True
                                    else:
                                        should_log = False

                                if should_log:
                                    # Get queue size outside stream lock
                                    with self._lock:
                                        audio_queue_ref = self.audio_queues.get(my_stream_label)
                                    qsize = audio_queue_ref.qsize() if audio_queue_ref else 0

                                    # Get rx_age from audio engine (if available)
                                    rx_age = 999.9
                                    if self.audio_engine:
                                        try:
                                            with self.audio_engine._lock:
                                                last_rx = self.audio_engine.last_tcp_rx_ts.get(my_stream_label, 0.0)
                                            rx_age = current_time - last_rx if last_rx > 0 else 999.9
                                        except Exception:
                                            pass

                                    # Calculate speech age (time since last speech detected)
                                    speech_age = current_time - captured_stream_state.last_speech_ts if captured_stream_state.last_speech_ts > 0 else 999.0
                                    
                                    # Calculate silence ratio
                                    total_frames = captured_stream_state.silent_frame_count + max(1, enq_count - captured_stream_state.silent_frame_count)
                                    silence_ratio = captured_stream_state.silent_frame_count / total_frames if total_frames > 0 else 0.0

                                    # Print health log OUTSIDE all locks (Requirement 1: enhanced counters + speech tracking)
                                    print(
                                        f"[HEALTH {my_stream_label}] rx_age={rx_age:.2f}s enq_age={enq_age:.2f}s sent_age={sent_age:.2f}s transcript_age={transcript_age:.2f}s speech_age={speech_age:.2f}s silence={silence_ratio:.1%} q={qsize} drop={dropped} reconn={reconn} enq={enq_count} sent={sent_count} transcripts={transcript_count}"
                                    )

                                    # WATCHDOG: VAD-aware stall detection (Requirement 4)
                                    # Only trigger reconnect if:
                                    # 1) Audio is being sent recently (sent_age < 5s)
                                    # 2) Speech was detected recently (speech_age < 20s)
                                    # 3) No transcript for 15s after speech
                                    # 4) At least one transcript has been received (not initial silence)
                                    stall_after_speech_seconds = float(os.getenv("STALL_AFTER_SPEECH_SECONDS", "15"))
                                    speech_detection_window = float(os.getenv("SPEECH_DETECTION_WINDOW", "20"))
                                    
                                    if sent_age < 5.0 and speech_age < speech_detection_window and transcript_age > stall_after_speech_seconds and transcript_count > 0:
                                        print(
                                            f"[WATCHDOG {my_stream_label}] STALL DETECTED: Audio sent recently ({sent_age:.1f}s ago), speech detected {speech_age:.1f}s ago, but no transcript for {transcript_age:.1f}s. Forcing reconnect..."
                                        )
                                        captured_stream_state.closed_event.set()
                                        captured_stream_state.connection_closed = True
                                    elif sent_age < 5.0 and speech_age >= speech_detection_window and transcript_age > stall_after_speech_seconds:
                                        # Stream is silent - don't reconnect
                                        if transcript_age > 30.0:  # Only log if silence is prolonged
                                            print(
                                                f"[WATCHDOG {my_stream_label}] No transcript but stream is silent (speech_age={speech_age:.1f}s, silence={silence_ratio:.1%}); skipping reconnect."
                                            )

                                    # WATCHDOG: Check for high queue size (Requirement 3)
                                    # If qsize >100 for more than 5s, trigger reconnect
                                    if qsize > 100:
                                        with captured_stream_state.lock:
                                            if captured_stream_state.high_qsize_start_ts == 0.0:
                                                captured_stream_state.high_qsize_start_ts = current_time
                                                print(f"[WATCHDOG {my_stream_label}] High queue size detected: {qsize}")
                                            elif current_time - captured_stream_state.high_qsize_start_ts > 5.0:
                                                print(
                                                    f"[WATCHDOG {my_stream_label}] HIGH QSIZE TIMEOUT: Queue stuck at {qsize} for >5s. Forcing reconnect..."
                                                )
                                                captured_stream_state.closed_event.set()
                                                captured_stream_state.connection_closed = True
                                                captured_stream_state.high_qsize_start_ts = 0.0  # Reset
                                    else:
                                        # Queue size back to normal, reset timer
                                        with captured_stream_state.lock:
                                            captured_stream_state.high_qsize_start_ts = 0.0

                            # Check stop event for clean shutdown (lock-free)
                            if captured_stream_state.stop_event.is_set():
                                print(f"[STREAM-{my_stream_label}][W-{my_worker_id}] Stop event set, exiting worker")
                                break

                            # Get state using per-stream lock
                            with captured_stream_state.lock:
                                if not captured_stream_state.active:
                                    should_exit = True
                                    conn = None
                                else:
                                    conn = captured_stream_state.connection

                            # Get audio queue using global lock (dict access only)
                            with self._lock:
                                audio_queue = self.audio_queues.get(my_stream_label)

                            # Check connection closed using lock-free Event
                            connection_closed = captured_stream_state.closed_event.is_set()

                            if should_exit:
                                print(f"[STREAM-{my_stream_label}][W-{my_worker_id}] Stream inactive, exiting worker")
                                break

                            if not conn or not audio_queue:
                                time.sleep(0.1)
                                continue

                            # If connection is closed, try to reconnect
                            if connection_closed:
                                print(
                                    f"[STREAM-{my_stream_label}][W-{my_worker_id}] Connection closed, attempting reconnection..."
                                )
                                new_conn, new_client = self._reconnect_stream(
                                    captured_stream_state, on_message, on_error, on_close
                                )
                                if new_conn and new_client:
                                    conn = new_conn
                                    consecutive_errors = 0
                                    connection_closed = False
                                    print(f"[STREAM-{my_stream_label}][W-{my_worker_id}] Reconnection successful")

                                    # Send initial keepalive as fallback (SDK should handle, but safety first)
                                    # Try both keep_alive() and keepalive() for SDK compatibility
                                    try:
                                        if hasattr(conn, "keep_alive"):
                                            conn.keep_alive()
                                        elif hasattr(conn, "keepalive"):
                                            conn.keepalive()
                                        time.time()
                                        last_audio_sent = time.time()
                                        print(
                                            f"[STREAM-{my_stream_label}][W-{my_worker_id}] Initial keepalive sent after reconnection"
                                        )
                                    except Exception as ka_err:
                                        print(
                                            f"[STREAM-{my_stream_label}][W-{my_worker_id}] Keepalive not needed (SDK handles it): {ka_err}"
                                        )
                                else:
                                    print(
                                        f"[STREAM-{my_stream_label}][W-{my_worker_id}] Reconnection FAILED, retrying in 2s"
                                    )
                                    time.sleep(2.0)
                                    conn = None
                                continue

                            # Minimal fallback keepalive (SDK should handle most of this)
                            # Only send if queue empty AND no audio for 8+ seconds
                            # Deepgram timeout is ~10s, so 8s gives 2s safety margin
                            current_time = time.time()
                            if current_time - last_audio_sent > 8.0 and audio_queue and audio_queue.empty():
                                try:
                                    # Check if connection still valid using lock-free Event
                                    if not captured_stream_state.closed_event.is_set():
                                        # Try both method names for SDK compatibility
                                        if hasattr(conn, "keep_alive"):
                                            conn.keep_alive()
                                        elif hasattr(conn, "keepalive"):
                                            conn.keepalive()
                                        last_audio_sent = current_time
                                        if iteration_count % 30 == 0:  # Log every 30 iterations when idle
                                            print(
                                                f"[STREAM-{my_stream_label}][W-{my_worker_id}] Fallback keepalive sent (SDK keepalive should handle this)"
                                            )
                                except Exception as ka_err:
                                    print(
                                        f"[STREAM-{my_stream_label}][W-{my_worker_id}] Keepalive not needed or failed (SDK handles it): {ka_err}"
                                    )
                                    # Don't mark connection closed - SDK keepalive should be working

                            # Try to get audio from queue with short timeout
                            try:
                                audio_data = audio_queue.get(timeout=0.1)
                                if audio_data:
                                    # Update dequeued counter (Requirement 1)
                                    with captured_stream_state.lock:
                                        captured_stream_state.audio_dequeued_count += 1

                                    # Verify connection is still valid before sending (lock-free)
                                    if captured_stream_state.closed_event.is_set():
                                        continue  # Skip send, will reconnect on next iteration

                                    # Send audio data to Deepgram WITH TIMEOUT (Requirement 2)
                                    try:
                                        # Use timeout wrapper to prevent blocking forever
                                        send_success = send_with_timeout(conn, audio_data, timeout=2.0)

                                        if not send_success:
                                            # Send timed out - connection likely dead
                                            print(
                                                f"[STREAM-{my_stream_label}][W-{my_worker_id}] Send TIMEOUT: Marking connection as closed"
                                            )
                                            captured_stream_state.closed_event.set()
                                            captured_stream_state.connection_closed = True
                                            connection_closed = True
                                            time.sleep(0.5)
                                            continue

                                        # Send succeeded
                                        consecutive_errors = 0
                                        send_time = time.time()
                                        last_audio_sent = send_time

                                        # Log every 50th send to show audio is flowing
                                        if iteration_count % 50 == 0:
                                            print(
                                                f"[STREAM-{my_stream_label}][W-{my_worker_id}] Sent audio packet (iteration {iteration_count})"
                                            )

                                        # Update health timestamp and sent counter on successful send (Requirement 1)
                                        with captured_stream_state.lock:
                                            captured_stream_state.last_sent_ts = send_time
                                            captured_stream_state.audio_sent_count += 1

                                    except Exception as send_err:
                                        print(
                                            f"[STREAM-{my_stream_label}][W-{my_worker_id}] Send failed: {type(send_err).__name__}: {send_err}"
                                        )
                                        print(
                                            f"[STREAM-{my_stream_label}][W-{my_worker_id}] Marking connection as closed, will attempt reconnect"
                                        )
                                        # Signal connection closed using lock-free Event
                                        captured_stream_state.closed_event.set()
                                        captured_stream_state.connection_closed = True
                                        connection_closed = True
                                        time.sleep(0.5)
                                        continue
                            except queue.Empty:
                                # No audio available - keepalive will be sent at top of loop if needed
                                pass
                            except Exception as e:
                                consecutive_errors += 1
                                print(
                                    f"[STREAM-{my_stream_label}][W-{my_worker_id}] Worker loop exception: {type(e).__name__}: {e}"
                                )
                                if consecutive_errors >= max_errors:
                                    print(
                                        f"[STREAM-{my_stream_label}][W-{my_worker_id}] Too many consecutive errors, marking connection as closed"
                                    )
                                    # Signal connection closed using lock-free Event
                                    captured_stream_state.closed_event.set()
                                    captured_stream_state.connection_closed = True
                                    consecutive_errors = 0
                                    time.sleep(1.0)
                                    continue
                                time.sleep(0.1)
                                continue

                        except Exception as loop_exception:
                            print(f"[STREAM-{my_stream_label}][W-{my_worker_id}] UNHANDLED EXCEPTION in worker loop!")
                            print(
                                f"[STREAM-{my_stream_label}][W-{my_worker_id}] Exception: {type(loop_exception).__name__}: {loop_exception}"
                            )
                            import traceback

                            traceback.print_exc()
                            break

                except Exception as outer_exception:
                    print(
                        f"[STREAM-{my_stream_label}][W-{my_worker_id}] OUTER EXCEPTION: {type(outer_exception).__name__}: {outer_exception}"
                    )
                    import traceback

                    traceback.print_exc()
                finally:
                    print(f"[STREAM-{my_stream_label}][W-{my_worker_id}] === Worker thread EXITING ===")

            # CRITICAL: Create thread and store reference to prevent duplicate spawns
            worker_thread = threading.Thread(
                target=send_audio_worker,
                daemon=True,
                name=f"Worker-{captured_stream_state.stream_label}-{captured_stream_state.worker_id}",
            )

            # Store thread reference under lock
            with self._lock:
                captured_stream_state.worker_thread = worker_thread

            worker_thread.start()
            print(
                f"[STREAM-{captured_stream_state.stream_label}][W-{captured_stream_state.worker_id}] === Worker thread SPAWNED (thread name: {worker_thread.name}) ==="
            )

        except Exception as e:
            print(f"Error starting Deepgram stream for {stream_label}: {e}")
            import traceback

            traceback.print_exc()
            # Fall back to placeholder mode
            self.deepgram_available = False

    def send_audio(self, stream_label: str, audio_data: bytes):
        """Send audio to Deepgram.
        Uses minimal global lock for dict access, per-stream lock for state check.
        Bounded queue with drop-oldest policy for backpressure.
        """
        # Get references under global lock (dict access only)
        with self._lock:
            stream_state = self.streams.get(stream_label)
            audio_queue = self.audio_queues.get(stream_label)

        if not stream_state:
            return

        # Compute RMS for speech activity detection (lightweight, no lock needed)
        rms = self._compute_rms_lightweight(audio_data)
        is_speech = rms > stream_state.speech_rms_threshold

        # Check active state under per-stream lock
        with stream_state.lock:
            if not stream_state.active:
                return
            worker_id = stream_state.worker_id
            
            # Update speech activity tracking
            if is_speech:
                stream_state.last_speech_ts = time.time()
                stream_state.silent_frame_count = 0
            else:
                stream_state.silent_frame_count += 1

        if self.deepgram_available and self.api_key:
            # Queue audio OUTSIDE any lock
            if audio_queue:
                try:
                    audio_queue.put_nowait(audio_data)
                    # Update health timestamp and enqueued counter on successful enqueue (Requirement 1)
                    with stream_state.lock:
                        stream_state.last_enqueued_ts = time.time()
                        stream_state.audio_enqueued_count += 1

                except queue.Full:
                    # Drop-oldest policy: remove oldest packet, enqueue newest
                    try:
                        audio_queue.get_nowait()
                        audio_queue.put_nowait(audio_data)
                        # Track dropped packets for health monitoring
                        with stream_state.lock:
                            stream_state.dropped_packets += 1
                            stream_state.last_enqueued_ts = time.time()
                            stream_state.audio_enqueued_count += 1
                        # Log drops but rate-limit to avoid log spam
                        if stream_state.dropped_packets % 10 == 0:
                            print(
                                f"[QUEUE-{stream_label}][W-{worker_id}] Queue full, dropped {stream_state.dropped_packets} packets total"
                            )
                    except queue.Empty:
                        # Rare race: queue emptied between full check and get
                        try:
                            audio_queue.put_nowait(audio_data)
                            with stream_state.lock:
                                stream_state.last_enqueued_ts = time.time()
                                stream_state.audio_enqueued_count += 1
                        except queue.Full:
                            # Extremely rare: queue went from empty to full between get and put
                            print(f"[QUEUE-{stream_label}][W-{worker_id}] Race condition: queue full after empty")
        else:
            # Placeholder mode
            pass

    @staticmethod
    def _compute_rms_lightweight(audio_data: bytes) -> float:
        """Compute RMS level quickly for speech detection.
        
        Args:
            audio_data: Raw PCM audio bytes (int16 little-endian)
            
        Returns:
            RMS level as a float
        """
        if not audio_data or len(audio_data) < 2:
            return 0.0
        
        # Unpack int16 samples
        import struct
        num_samples = len(audio_data) // 2
        samples = struct.unpack(f"<{num_samples}h", audio_data)
        
        # Compute RMS (fast version)
        sum_squares = sum(s * s for s in samples)
        mean_square = sum_squares / num_samples
        rms = (mean_square ** 0.5)  # sqrt without numpy
        
        return rms

    def stop_stream(self, stream_label: str):
        """Stop Deepgram stream.
        Uses per-stream lock and increments generation to prevent zombie reconnects.
        Joins worker thread with timeout for clean shutdown.
        """
        print(f"[STREAM-{stream_label}] Stopping stream")

        # Get stream state reference under global lock
        with self._lock:
            stream_state = self.streams.get(stream_label)

        if stream_state:
            # Signal worker to stop (lock-free)
            stream_state.stop_event.set()

            # Update state under per-stream lock
            with stream_state.lock:
                worker_id = stream_state.worker_id
                worker_thread = stream_state.worker_thread
                print(f"[STREAM-{stream_label}][W-{worker_id}] Marking stream inactive")
                stream_state.active = False
                stream_state.generation += 1  # Increment to invalidate in-flight reconnects
                old_conn = stream_state.connection
                stream_state.connection = None
                stream_state.client = None

            # Close connection OUTSIDE lock (blocking I/O)
            if old_conn:
                try:
                    old_conn.finish()
                except Exception as e:
                    print(f"[STREAM-{stream_label}][W-{worker_id}] Error closing connection: {e}")

            # Join worker thread with timeout (robust shutdown)
            if worker_thread and worker_thread.is_alive():
                print(f"[STREAM-{stream_label}][W-{worker_id}] Waiting for worker thread to exit (timeout=2s)")
                worker_thread.join(timeout=2.0)
                if worker_thread.is_alive():
                    print(f"[STREAM-{stream_label}][W-{worker_id}] WARNING: Worker thread did not exit within timeout")
                else:
                    print(f"[STREAM-{stream_label}][W-{worker_id}] Worker thread exited cleanly")

        print(f"[STREAM-{stream_label}] Stream stopped")

    def shutdown(self):
        """Shutdown all streams.
        Uses per-stream locks for thread safety.
        Joins worker threads with timeout for robust shutdown.
        """
        print("[TRANSCRIBER] Shutting down all streams")

        # Get list of streams under global lock
        with self._lock:
            stream_list = list(self.streams.items())

        # Signal all workers to stop (lock-free)
        for stream_label, stream_state in stream_list:
            stream_state.stop_event.set()
            print(f"[STREAM-{stream_label}][W-{stream_state.worker_id}] Stop event set")

        # Mark all streams as inactive and collect connections to close
        connections_to_close = []
        workers_to_join = []
        for stream_label, stream_state in stream_list:
            with stream_state.lock:
                worker_id = stream_state.worker_id
                print(f"[STREAM-{stream_label}][W-{worker_id}] Marking inactive for shutdown")
                stream_state.active = False
                stream_state.generation += 1  # Invalidate any in-flight reconnects
                if stream_state.connection:
                    connections_to_close.append((stream_label, worker_id, stream_state.connection))
                    stream_state.connection = None
                    stream_state.client = None
                if stream_state.worker_thread:
                    workers_to_join.append((stream_label, worker_id, stream_state.worker_thread))

        # Close connections OUTSIDE locks (blocking I/O)
        for stream_label, worker_id, conn in connections_to_close:
            try:
                conn.finish()
            except Exception as e:
                print(f"[STREAM-{stream_label}][W-{worker_id}] Error during shutdown: {e}")

        # Join worker threads with timeout (robust shutdown)
        for stream_label, worker_id, worker_thread in workers_to_join:
            if worker_thread.is_alive():
                print(f"[STREAM-{stream_label}][W-{worker_id}] Waiting for worker thread to exit (timeout=2s)")
                worker_thread.join(timeout=2.0)
                if worker_thread.is_alive():
                    print(f"[STREAM-{stream_label}][W-{worker_id}] WARNING: Worker thread did not exit within timeout")
                else:
                    print(f"[STREAM-{stream_label}][W-{worker_id}] Worker thread exited cleanly")

        # Clear dictionaries under global lock
        with self._lock:
            self.streams.clear()
            self.audio_queues.clear()

        print("[TRANSCRIBER] Shutdown complete")

    def _start_placeholder_stream(self, stream_label: str):
        """Start placeholder transcription mode with minimal worker thread.

        This creates a worker thread that consumes audio from the queue
        but doesn't actually transcribe. It updates counters and health
        the same way tests expect.
        """
        with self._lock:
            stream_state = self.streams.get(stream_label)
            if not stream_state:
                print(f"[STREAM-{stream_label}] ERROR: Stream state not found in _start_placeholder_stream")
                return

            # GUARD: Check if worker already exists
            if stream_state.worker_thread is not None:
                print(f"[STREAM-{stream_label}][W-{stream_state.worker_id}] ERROR: Worker thread already exists!")
                return

        # Capture stream_state
        captured_stream_state = stream_state

        def placeholder_worker():
            """Minimal worker that drains audio queue without transcribing."""
            my_stream_label = captured_stream_state.stream_label
            my_worker_id = captured_stream_state.worker_id
            audio_queue = self.audio_queues.get(my_stream_label)

            print(f"[STREAM-{my_stream_label}][W-{my_worker_id}] Placeholder worker started")

            try:
                while captured_stream_state.active:
                    try:
                        # Drain queue with timeout
                        audio_queue.get(timeout=0.5)

                        # Update counters
                        with captured_stream_state.lock:
                            captured_stream_state.audio_packets_sent_count += 1
                            captured_stream_state.last_packet_sent_ts = time.time()

                    except queue.Empty:
                        continue
                    except Exception as e:
                        print(f"[STREAM-{my_stream_label}][W-{my_worker_id}] Error in placeholder worker: {e}")
                        break
            finally:
                print(f"[STREAM-{my_stream_label}][W-{my_worker_id}] Placeholder worker exiting")

        # Start worker thread
        worker_thread = threading.Thread(
            target=placeholder_worker, daemon=True, name=f"Placeholder-{stream_label}-{stream_state.worker_id}"
        )

        # Store thread reference
        with self._lock:
            if stream_state == self.streams.get(stream_label):  # Double-check still valid
                stream_state.worker_thread = worker_thread
                worker_thread.start()
                print(f"[STREAM-{stream_label}][W-{stream_state.worker_id}] Placeholder worker thread started")
