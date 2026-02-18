"""Audio engine lifecycle and TCP client management."""

import queue
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional


class AudioEngine:
    """Manages the native audio engine process and TCP connections."""

    MIC_PORT = 17711
    LOOPBACK_PORT = 17712

    def __init__(self, engine_exe: str = None):
        from backend.audio_diagnostics import AudioDiagnostics
        from backend.config import Config

        self.ENGINE_EXE = engine_exe or Config.ENGINE_EXE
        self.engine_process: Optional[subprocess.Popen] = None
        self.mic_socket: Optional[socket.socket] = None
        self.loopback_socket: Optional[socket.socket] = None
        self.mic_bytes_received = 0
        self.loopback_bytes_received = 0
        self.transcriber: Optional[object] = None  # Transcriber instance
        self._lock = threading.Lock()
        # Health monitoring: track last TCP receive timestamps
        self.last_tcp_rx_ts = {"A": 0.0, "B": 0.0}
        # Connection state tracking
        self.mic_connected = False
        self.loopback_connected = False
        self.mic_reconnect_count = 0
        self.loopback_reconnect_count = 0
        # Engine supervision
        self.engine_restart_count = 0
        self.last_engine_restart_ts = 0.0
        self.engine_monitor_thread: Optional[threading.Thread] = None
        # Stop event for clean shutdown
        self._stop_event = threading.Event()
        self._reader_threads = []  # Track reader threads for join
        # Audio queues for non-blocking TCP drain (bounded to prevent memory bloat)
        self.mic_queue = queue.Queue(maxsize=100)  # ~2 seconds of audio at 20ms frames
        self.loopback_queue = queue.Queue(maxsize=100)
        # Drop counters for backpressure visibility
        self.mic_drops = 0
        self.loopback_drops = 0
        # Audio diagnostics for RMS monitoring
        self.audio_diagnostics = AudioDiagnostics(log_interval_seconds=5.0)
        # Track bytes/sec for silence warnings
        self.current_mic_bytes_per_sec = 0
        self.current_loopback_bytes_per_sec = 0

    def set_transcriber(self, transcriber):
        """Set the transcriber instance to forward audio data to."""
        with self._lock:
            self.transcriber = transcriber

    def start(self) -> dict[str, any]:
        """Start the audio engine and connect TCP clients."""
        with self._lock:
            if self.engine_process is not None:
                return {"error": "Engine already running"}

            # Spawn engine process
            engine_path = Path(self.ENGINE_EXE)
            if not engine_path.exists():
                return {"error": f"Engine executable not found: {engine_path}"}

            try:
                # Start engine with console output inherited (for debugging crashes)
                # stdout=None, stderr=None makes subprocess inherit parent's console
                creation_flags = 0
                if sys.platform == "win32":
                    creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP

                self.engine_process = subprocess.Popen(
                    [str(engine_path)], stdout=None, stderr=None, creationflags=creation_flags
                )

                print(f"[AUDIO_ENGINE] Engine process started (PID: {self.engine_process.pid})")

                # Wait a bit for engine to start TCP server
                time.sleep(0.5)

                # Connect TCP clients
                self.mic_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self.loopback_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

                # Set socket timeouts for clean shutdown (1 second)
                self.mic_socket.settimeout(1.0)
                self.loopback_socket.settimeout(1.0)

                try:
                    self.mic_socket.connect(("127.0.0.1", self.MIC_PORT))
                    self.loopback_socket.connect(("127.0.0.1", self.LOOPBACK_PORT))
                except ConnectionRefusedError:
                    self.stop()
                    return {"error": "Failed to connect to engine TCP server"}

                # Reset byte counters, queues, and stop event
                self.mic_bytes_received = 0
                self.loopback_bytes_received = 0
                self.mic_connected = True
                self.loopback_connected = True
                self.mic_reconnect_count = 0
                self.loopback_reconnect_count = 0
                self.mic_drops = 0
                self.loopback_drops = 0
                # Clear queues
                while not self.mic_queue.empty():
                    try:
                        self.mic_queue.get_nowait()
                    except queue.Empty:
                        break
                while not self.loopback_queue.empty():
                    try:
                        self.loopback_queue.get_nowait()
                    except queue.Empty:
                        break
                self._stop_event.clear()
                self._reader_threads = []

                # Start background threads to read data (TCP drain threads)
                mic_thread = threading.Thread(target=self._read_mic_stream, daemon=True, name="TCP-Mic-Reader")
                loopback_thread = threading.Thread(
                    target=self._read_loopback_stream, daemon=True, name="TCP-Loopback-Reader"
                )
                # Start consumer threads to process queued data
                mic_consumer = threading.Thread(target=self._process_mic_queue, daemon=True, name="Mic-Queue-Consumer")
                loopback_consumer = threading.Thread(
                    target=self._process_loopback_queue, daemon=True, name="Loopback-Queue-Consumer"
                )
                mic_thread.start()
                loopback_thread.start()
                mic_consumer.start()
                loopback_consumer.start()
                self._reader_threads = [mic_thread, loopback_thread, mic_consumer, loopback_consumer]

                # Start engine health monitor
                monitor_thread = threading.Thread(
                    target=self._monitor_engine_health, daemon=True, name="Engine-Monitor"
                )
                monitor_thread.start()
                self.engine_monitor_thread = monitor_thread

                return {"status": "started"}

            except Exception as e:
                self.stop()
                return {"error": str(e)}

    def stop(self) -> dict[str, any]:
        """Stop the engine and close TCP connections.
        Uses stop event and timeouts for clean shutdown.
        """
        print("[AUDIO_ENGINE] Stopping...")

        # Signal reader threads AND supervisor to stop (prevent restart during shutdown)
        self._stop_event.set()

        # Get socket references under lock
        with self._lock:
            mic_sock = self.mic_socket
            loopback_sock = self.loopback_socket
            engine_proc = self.engine_process
            reader_threads = self._reader_threads[:]
            monitor_thread = self.engine_monitor_thread

        # Shutdown sockets to unblock recv (outside lock)
        if mic_sock:
            try:
                mic_sock.shutdown(socket.SHUT_RDWR)
            except OSError as e:
                print(f"[AUDIO_ENGINE] Error shutting down mic socket: {e}")
            try:
                mic_sock.close()
            except OSError as e:
                print(f"[AUDIO_ENGINE] Error closing mic socket: {e}")

        if loopback_sock:
            try:
                loopback_sock.shutdown(socket.SHUT_RDWR)
            except OSError as e:
                print(f"[AUDIO_ENGINE] Error shutting down loopback socket: {e}")
            try:
                loopback_sock.close()
            except OSError as e:
                print(f"[AUDIO_ENGINE] Error closing loopback socket: {e}")

        # Join monitor thread with timeout
        if monitor_thread and monitor_thread.is_alive():
            monitor_thread.join(timeout=2.0)
            if monitor_thread.is_alive():
                print("[AUDIO_ENGINE] WARNING: Engine-Monitor did not exit within timeout")
            else:
                print("[AUDIO_ENGINE] Engine-Monitor exited cleanly")

        # Join reader threads with timeout
        for thread in reader_threads:
            if thread.is_alive():
                thread.join(timeout=2.0)
                if thread.is_alive():
                    print(f"[AUDIO_ENGINE] WARNING: {thread.name} did not exit within timeout")
                else:
                    print(f"[AUDIO_ENGINE] {thread.name} exited cleanly")

        # Terminate engine process with timeout
        if engine_proc:
            try:
                # On Windows, terminate process group to kill all child threads
                if sys.platform == "win32":
                    # Use taskkill to terminate process tree
                    try:
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(engine_proc.pid)], capture_output=True, timeout=2.0
                        )
                    except (subprocess.TimeoutExpired, subprocess.SubprocessError) as e:
                        # Fallback to standard terminate
                        print(f"[AUDIO_ENGINE] taskkill failed: {e}, using terminate()")
                        engine_proc.terminate()
                else:
                    engine_proc.terminate()

                engine_proc.wait(timeout=2.0)
                print("[AUDIO_ENGINE] Engine process terminated")
            except subprocess.TimeoutExpired:
                print("[AUDIO_ENGINE] Engine process did not terminate, killing")
                try:
                    engine_proc.kill()
                    engine_proc.wait(timeout=1.0)
                except (subprocess.TimeoutExpired, OSError) as e:
                    print(f"[AUDIO_ENGINE] Failed to kill engine: {e}")
            except Exception as e:
                print(f"[AUDIO_ENGINE] Error during engine termination: {e}")

        # Clear references under lock
        with self._lock:
            self.mic_socket = None
            self.loopback_socket = None
            self.mic_connected = False
            self.loopback_connected = False
            self.engine_process = None
            self.engine_monitor_thread = None
            self._reader_threads = []

        print("[AUDIO_ENGINE] Stopped")
        return {"status": "stopped"}

    def get_status(self) -> dict[str, any]:
        """Get current engine status with connection details and health signals."""
        with self._lock:
            running = self.engine_process is not None and self.engine_process.poll() is None

            # Calculate rx ages
            current_time = time.time()
            mic_rx_age_ms = (current_time - self.last_tcp_rx_ts["A"]) * 1000 if self.last_tcp_rx_ts["A"] > 0 else None
            loopback_rx_age_ms = (
                (current_time - self.last_tcp_rx_ts["B"]) * 1000 if self.last_tcp_rx_ts["B"] > 0 else None
            )
            
            # Compute health signals
            mic_silent = False
            mic_warning = None
            loopback_silent = False
            loopback_warning = None
            
            # Check if mic is silent (connected but no audio)
            # Threshold: < 20000 bytes/sec (~10 sec of silence) for > 5 seconds
            if self.mic_connected and self.current_mic_bytes_per_sec < 20000:
                # Check how long we've been silent
                if self.last_tcp_rx_ts["A"] > 0 and (current_time - self.last_tcp_rx_ts["A"]) > 5.0:
                    mic_silent = True
                    mic_warning = "Mic connected but silent — check Windows mic permissions, correct device selection (MIC_DEVICE_NAME), or volume level"
            
            # Check loopback health
            if self.loopback_connected and self.current_loopback_bytes_per_sec < 20000:
                if self.last_tcp_rx_ts["B"] > 0 and (current_time - self.last_tcp_rx_ts["B"]) > 5.0:
                    loopback_silent = True
                    loopback_warning = "Loopback connected but silent — no audio playing or volume muted"

            return {
                "engine": {"running": running, "restart_count": self.engine_restart_count},
                "mic": {
                    "tcp_connected": self.mic_connected,
                    "bytes_received": self.mic_bytes_received,
                    "bytes_per_sec": self.current_mic_bytes_per_sec,
                    "reconnect_count": self.mic_reconnect_count,
                    "last_rx_age_ms": mic_rx_age_ms,
                    "drops": self.mic_drops,
                    "silent": mic_silent,
                    "warning": mic_warning,
                },
                "loopback": {
                    "tcp_connected": self.loopback_connected,
                    "bytes_received": self.loopback_bytes_received,
                    "bytes_per_sec": self.current_loopback_bytes_per_sec,
                    "reconnect_count": self.loopback_reconnect_count,
                    "last_rx_age_ms": loopback_rx_age_ms,
                    "drops": self.loopback_drops,
                    "silent": loopback_silent,
                    "warning": loopback_warning,
                },
            }

    def _is_engine_alive(self) -> bool:
        """Check if engine process is alive."""
        with self._lock:
            proc = self.engine_process

        if proc is None:
            return False

        return proc.poll() is None

    def _restart_engine(self) -> bool:
        """Restart the engine process.

        Returns:
            True if restart succeeded, False otherwise
        """
        print("[ENGINE_SUPERVISOR] Restarting engine process...")

        # Prevent restart spam (max 1 restart per 5 seconds)
        current_time = time.time()
        with self._lock:
            if current_time - self.last_engine_restart_ts < 5.0:
                print("[ENGINE_SUPERVISOR] Restart throttled (last restart was < 5s ago)")
                return False
            self.last_engine_restart_ts = current_time

        # Kill old process if exists
        with self._lock:
            old_proc = self.engine_process
            self.engine_process = None

        if old_proc:
            try:
                old_proc.terminate()
                old_proc.wait(timeout=2.0)
            except (subprocess.TimeoutExpired, OSError) as e:
                print(f"[ENGINE_SUPERVISOR] Error terminating old process: {e}")
                try:
                    old_proc.kill()
                    old_proc.wait(timeout=1.0)
                except (subprocess.TimeoutExpired, OSError) as kill_err:
                    print(f"[ENGINE_SUPERVISOR] Failed to kill old process: {kill_err}")

        # Wait for Windows port cleanup before restarting
        print("[ENGINE_SUPERVISOR] Waiting 1.0s for port cleanup...")
        time.sleep(1.0)

        # Start new process
        engine_path = Path(self.ENGINE_EXE)
        if not engine_path.exists():
            print(f"[ENGINE_SUPERVISOR] Engine executable not found: {engine_path}")
            return False

        try:
            # Start engine with console output inherited (for debugging crashes)
            creation_flags = 0
            if sys.platform == "win32":
                creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP

            new_proc = subprocess.Popen([str(engine_path)], stdout=None, stderr=None, creationflags=creation_flags)

            with self._lock:
                self.engine_process = new_proc
                self.engine_restart_count += 1

            print(
                f"[ENGINE_SUPERVISOR] Engine restarted successfully (PID: {new_proc.pid}, restart count: {self.engine_restart_count})"
            )

            # Wait for engine to start TCP server
            time.sleep(1.0)
            return True

        except Exception as e:
            print(f"[ENGINE_SUPERVISOR] Failed to restart engine: {e}")
            return False

    def _monitor_engine_health(self):
        """Background thread to monitor engine process health.
        Restarts engine if it dies.
        """
        print("[ENGINE_SUPERVISOR] Health monitor started")

        while not self._stop_event.is_set():
            if not self._is_engine_alive():
                # Log exit code to diagnose crash
                with self._lock:
                    proc = self.engine_process

                if proc:
                    exit_code = proc.poll()
                    print(f"[ENGINE_SUPERVISOR] Engine process died with exit code: {exit_code}")

                    # Decode common Windows crash codes
                    if exit_code is not None:
                        if exit_code < 0:
                            # Negative exit codes on Windows are typically signals
                            print(f"[ENGINE_SUPERVISOR] Exit code indicates signal/crash (code: {exit_code})")
                        elif exit_code == 0xC0000005 or exit_code == -1073741819:
                            print("[ENGINE_SUPERVISOR] Exit code 0xC0000005 = ACCESS_VIOLATION (segfault/null pointer)")
                        elif exit_code == 0xC0000135 or exit_code == -1073741515:
                            print("[ENGINE_SUPERVISOR] Exit code 0xC0000135 = DLL_NOT_FOUND (missing dependency)")
                        elif exit_code == 0xC000013A or exit_code == -1073741510:
                            print("[ENGINE_SUPERVISOR] Exit code 0xC000013A = CTRL+C received")
                        elif exit_code > 0:
                            print(f"[ENGINE_SUPERVISOR] Exit code {exit_code} indicates error exit")

                # Only restart if not shutting down
                if not self._stop_event.is_set():
                    print("[ENGINE_SUPERVISOR] Attempting restart...")
                    if self._restart_engine():
                        # Engine restarted, sockets will reconnect automatically
                        # Mark sockets as disconnected to trigger reconnection
                        with self._lock:
                            self.mic_socket = None
                            self.loopback_socket = None
                            self.mic_connected = False
                            self.loopback_connected = False
                else:
                    print("[ENGINE_SUPERVISOR] Shutdown in progress, skipping restart")

            # Check every 2 seconds
            time.sleep(2.0)

        print("[ENGINE_SUPERVISOR] Health monitor stopped")

    def _connect_with_retry(self, port: int, stream_name: str, max_attempts: int = 3) -> Optional[socket.socket]:
        """Attempt to connect to TCP server with exponential backoff.

        Args:
            port: TCP port to connect to
            stream_name: Stream name for logging (e.g., "MIC", "LOOPBACK")
            max_attempts: Maximum connection attempts before giving up

        Returns:
            Connected socket or None if all attempts failed
        """
        backoff_delays = [0.5, 1.0, 2.0, 5.0, 5.0]  # Cap at 5 seconds

        for attempt in range(max_attempts):
            if self._stop_event.is_set():
                return None

            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.settimeout(1.0)
                sock.connect(("127.0.0.1", port))
                print(f"[TCP-{stream_name}] Connected to port {port}")
                return sock
            except (ConnectionRefusedError, OSError) as e:
                delay = backoff_delays[min(attempt, len(backoff_delays) - 1)]
                print(
                    f"[TCP-{stream_name}] Connection attempt {attempt + 1}/{max_attempts} failed: {e}. Retry in {delay}s"
                )
                if not self._stop_event.is_set():
                    time.sleep(delay)

        return None

    def _read_mic_stream(self):
        """Background thread to read mic stream data with auto-reconnect.
        Always drains TCP socket without blocking, enqueues data for processing.
        """
        print("[TCP-MIC] Reader thread started")
        consecutive_failures = 0
        disconnect_start_time = None
        last_stats_time = time.time()
        bytes_since_last_log = 0

        while not self._stop_event.is_set():
            # Ensure connected
            with self._lock:
                sock = self.mic_socket

            # If socket is None or marked disconnected, attempt reconnect
            if sock is None:
                # Track how long we've been disconnected
                if disconnect_start_time is None:
                    disconnect_start_time = time.time()
                else:
                    disconnect_duration = time.time() - disconnect_start_time
                    if disconnect_duration > 15.0:
                        # Escalate to engine restart after 15 seconds of failed reconnects
                        print(
                            f"[TCP-MIC] Failed to reconnect for {disconnect_duration:.1f}s, triggering engine restart..."
                        )
                        if not self._is_engine_alive():
                            print("[TCP-MIC] Engine already dead, monitor will restart it")
                        else:
                            print(
                                "[TCP-MIC] Engine appears alive but MIC port not accepting connections, restarting..."
                            )
                            if self._restart_engine():
                                disconnect_start_time = None  # Reset disconnect timer
                        time.sleep(2.0)
                        continue

                print("[TCP-MIC] Socket disconnected, attempting reconnect...")
                new_sock = self._connect_with_retry(self.MIC_PORT, "MIC", max_attempts=3)

                if new_sock:
                    # Set shorter timeout for responsive draining
                    new_sock.settimeout(0.5)
                    with self._lock:
                        self.mic_socket = new_sock
                        self.mic_connected = True
                        self.mic_reconnect_count += 1
                    sock = new_sock
                    consecutive_failures = 0
                    disconnect_start_time = None  # Reset disconnect timer
                    print(f"[TCP-MIC] Reconnected successfully (total reconnects: {self.mic_reconnect_count})")
                else:
                    # Failed to reconnect, wait before retry
                    with self._lock:
                        self.mic_connected = False
                    time.sleep(2.0)
                    continue

            # Read data loop - always drain without blocking
            try:
                data = sock.recv(1920)  # 20ms frame = 960 samples * 2 bytes

                if not data:
                    # Socket closed by peer (recv returned b'')
                    print("[TCP-MIC] Socket closed by peer (0 bytes received). Will attempt reconnect.")
                    with self._lock:
                        self.mic_socket = None
                        self.mic_connected = False
                    try:
                        sock.close()
                    except OSError as e:
                        print(f"[TCP-MIC] Error closing socket on disconnect: {e}")
                    continue

                # Success: enqueue data without blocking
                consecutive_failures = 0
                current_time = time.time()
                bytes_since_last_log += len(data)

                with self._lock:
                    self.mic_bytes_received += len(data)
                    self.last_tcp_rx_ts["A"] = current_time

                # Try to enqueue without blocking - drop if queue full
                try:
                    self.mic_queue.put_nowait(data)
                except queue.Full:
                    self.mic_drops += 1

                # Log stats every 5 seconds
                if current_time - last_stats_time >= 5.0:
                    elapsed = current_time - last_stats_time
                    bytes_per_sec = int(bytes_since_last_log / elapsed)
                    qsize = self.mic_queue.qsize()

                    # Store for silence checker
                    with self._lock:
                        self.current_mic_bytes_per_sec = bytes_per_sec

                    print(f"[TCP-MIC] rx_bytes/sec={bytes_per_sec}, drops={self.mic_drops}, qsize={qsize}")
                    last_stats_time = current_time
                    bytes_since_last_log = 0

            except socket.timeout:
                # Expected timeout, check stop event and continue
                consecutive_failures = 0
                continue

            except (ConnectionResetError, ConnectionAbortedError, OSError, BrokenPipeError) as e:
                # Connection error: log, close socket, mark for reconnect
                # Skip reconnect if shutting down
                if self._stop_event.is_set():
                    print(f"[TCP-MIC] Connection error during shutdown, exiting cleanly")
                    break
                
                print(f"[TCP-MIC] Connection error ({type(e).__name__}): {e}. Will attempt reconnect.")
                with self._lock:
                    self.mic_socket = None
                    self.mic_connected = False
                try:
                    sock.close()
                except OSError as e:
                    print(f"[TCP-MIC] Error closing socket on connection error: {e}")
                
                # Check stop event again before backoff/reconnect
                if self._stop_event.is_set():
                    break
                    
                consecutive_failures += 1
                time.sleep(min(consecutive_failures * 0.5, 5.0))  # Backoff
                continue

            except Exception as e:
                # Unexpected error: log but don't crash
                print(f"[TCP-MIC] Unexpected error ({type(e).__name__}): {e}")
                consecutive_failures += 1
                if consecutive_failures > 10:
                    print("[TCP-MIC] Too many consecutive failures, marking disconnected")
                    with self._lock:
                        self.mic_socket = None
                        self.mic_connected = False
                    try:
                        sock.close()
                    except OSError as e:
                        print(f"[TCP-MIC] Error closing socket: {e}")
                    consecutive_failures = 0
                time.sleep(0.1)
                continue

        print("[TCP-MIC] Reader thread exiting (stop event set)")

    def _read_loopback_stream(self):
        """Background thread to read loopback stream data with auto-reconnect.
        Always drains TCP socket without blocking, enqueues data for processing.
        """
        print("[TCP-LOOPBACK] Reader thread started")
        consecutive_failures = 0
        disconnect_start_time = None
        last_stats_time = time.time()
        bytes_since_last_log = 0

        while not self._stop_event.is_set():
            # Ensure connected
            with self._lock:
                sock = self.loopback_socket

            # If socket is None or marked disconnected, attempt reconnect
            if sock is None:
                # Track how long we've been disconnected
                if disconnect_start_time is None:
                    disconnect_start_time = time.time()
                else:
                    disconnect_duration = time.time() - disconnect_start_time
                    if disconnect_duration > 15.0:
                        # Escalate to engine restart after 15 seconds of failed reconnects
                        print(
                            f"[TCP-LOOPBACK] Failed to reconnect for {disconnect_duration:.1f}s, triggering engine restart..."
                        )
                        if not self._is_engine_alive():
                            print("[TCP-LOOPBACK] Engine already dead, monitor will restart it")
                        else:
                            print(
                                "[TCP-LOOPBACK] Engine appears alive but LOOPBACK port not accepting connections, restarting..."
                            )
                            if self._restart_engine():
                                disconnect_start_time = None  # Reset disconnect timer
                        time.sleep(2.0)
                        continue

                print("[TCP-LOOPBACK] Socket disconnected, attempting reconnect...")
                new_sock = self._connect_with_retry(self.LOOPBACK_PORT, "LOOPBACK", max_attempts=3)

                if new_sock:
                    # Set shorter timeout for responsive draining
                    new_sock.settimeout(0.5)
                    with self._lock:
                        self.loopback_socket = new_sock
                        self.loopback_connected = True
                        self.loopback_reconnect_count += 1
                    sock = new_sock
                    consecutive_failures = 0
                    disconnect_start_time = None  # Reset disconnect timer
                    print(
                        f"[TCP-LOOPBACK] Reconnected successfully (total reconnects: {self.loopback_reconnect_count})"
                    )
                else:
                    # Failed to reconnect, wait before retry
                    with self._lock:
                        self.loopback_connected = False
                    time.sleep(2.0)
                    continue

            # Read data loop - always drain without blocking
            try:
                data = sock.recv(1920)  # 20ms frame = 960 samples * 2 bytes

                if not data:
                    # Socket closed by peer (recv returned b'')
                    print("[TCP-LOOPBACK] Socket closed by peer (0 bytes received). Will attempt reconnect.")
                    with self._lock:
                        self.loopback_socket = None
                        self.loopback_connected = False
                    try:
                        sock.close()
                    except OSError as e:
                        print(f"[TCP-LOOPBACK] Error closing socket on disconnect: {e}")
                    continue

                # Success: enqueue data without blocking
                consecutive_failures = 0
                current_time = time.time()
                bytes_since_last_log += len(data)

                with self._lock:
                    self.loopback_bytes_received += len(data)
                    self.last_tcp_rx_ts["B"] = current_time

                # Try to enqueue without blocking - drop if queue full
                try:
                    self.loopback_queue.put_nowait(data)
                except queue.Full:
                    self.loopback_drops += 1

                # Log stats every 5 seconds
                if current_time - last_stats_time >= 5.0:
                    elapsed = current_time - last_stats_time
                    bytes_per_sec = int(bytes_since_last_log / elapsed)
                    qsize = self.loopback_queue.qsize()

                    # Store for silence checker
                    with self._lock:
                        self.current_loopback_bytes_per_sec = bytes_per_sec

                    print(f"[TCP-LOOPBACK] rx_bytes/sec={bytes_per_sec}, drops={self.loopback_drops}, qsize={qsize}")
                    last_stats_time = current_time
                    bytes_since_last_log = 0

            except socket.timeout:
                # Expected timeout, check stop event and continue
                consecutive_failures = 0
                continue

            except (ConnectionResetError, ConnectionAbortedError, OSError, BrokenPipeError) as e:
                # Connection error: log, close socket, mark for reconnect
                # Skip reconnect if shutting down
                if self._stop_event.is_set():
                    print(f"[TCP-LOOPBACK] Connection error during shutdown, exiting cleanly")
                    break
                
                print(f"[TCP-LOOPBACK] Connection error ({type(e).__name__}): {e}. Will attempt reconnect.")
                with self._lock:
                    self.loopback_socket = None
                    self.loopback_connected = False
                try:
                    sock.close()
                except OSError as e:
                    print(f"[TCP-LOOPBACK] Error closing socket on connection error: {e}")
                
                # Check stop event again before backoff/reconnect
                if self._stop_event.is_set():
                    break
                    
                consecutive_failures += 1
                time.sleep(min(consecutive_failures * 0.5, 5.0))  # Backoff
                continue

            except Exception as e:
                # Unexpected error: log but don't crash
                print(f"[TCP-LOOPBACK] Unexpected error ({type(e).__name__}): {e}")
                consecutive_failures += 1
                if consecutive_failures > 10:
                    print("[TCP-LOOPBACK] Too many consecutive failures, marking disconnected")
                    with self._lock:
                        self.loopback_socket = None
                        self.loopback_connected = False
                    try:
                        sock.close()
                    except OSError as e:
                        print(f"[TCP-LOOPBACK] Error closing socket: {e}")
                    consecutive_failures = 0
                time.sleep(0.1)
                continue

        print("[TCP-LOOPBACK] Reader thread exiting (stop event set)")

    def _process_mic_queue(self):
        """Consumer thread to process mic queue and forward to transcriber.
        This thread can block on transcriber without starving TCP recv.
        """
        print("[MIC-QUEUE-CONSUMER] Consumer thread started")

        while not self._stop_event.is_set():
            try:
                # Get data from queue with timeout to check stop event
                data = self.mic_queue.get(timeout=0.5)

                # Compute and log RMS diagnostics (rate-limited)
                stats = self.audio_diagnostics.log_audio_stats("A", data)

                # Check for prolonged silence (if stats were computed)
                if stats:
                    with self._lock:
                        bytes_per_sec = self.current_mic_bytes_per_sec
                    self.audio_diagnostics.check_prolonged_silence("A", stats["is_silent"], bytes_per_sec)

                # Forward to transcriber
                with self._lock:
                    transcriber = self.transcriber

                if transcriber and hasattr(transcriber, "send_audio"):
                    try:
                        transcriber.send_audio("A", data)
                    except Exception as send_err:
                        print(f"[MIC-QUEUE-CONSUMER] Error forwarding to transcriber: {send_err}")

            except queue.Empty:
                # Queue empty, continue checking stop event
                continue
            except Exception as e:
                print(f"[MIC-QUEUE-CONSUMER] Unexpected error: {e}")
                time.sleep(0.1)

        print("[MIC-QUEUE-CONSUMER] Consumer thread exiting (stop event set)")

    def _process_loopback_queue(self):
        """Consumer thread to process loopback queue and forward to transcriber.
        This thread can block on transcriber without starving TCP recv.
        """
        print("[LOOPBACK-QUEUE-CONSUMER] Consumer thread started")

        while not self._stop_event.is_set():
            try:
                # Get data from queue with timeout to check stop event
                data = self.loopback_queue.get(timeout=0.5)

                # Compute and log RMS diagnostics (rate-limited)
                stats = self.audio_diagnostics.log_audio_stats("B", data)

                # Check for prolonged silence (if stats were computed)
                if stats:
                    with self._lock:
                        bytes_per_sec = self.current_loopback_bytes_per_sec
                    self.audio_diagnostics.check_prolonged_silence("B", stats["is_silent"], bytes_per_sec)

                # Forward to transcriber
                with self._lock:
                    transcriber = self.transcriber

                if transcriber and hasattr(transcriber, "send_audio"):
                    try:
                        transcriber.send_audio("B", data)
                    except Exception as e:
                        print(f"[LOOPBACK-QUEUE-CONSUMER] Error forwarding to transcriber: {e}")

            except queue.Empty:
                # Queue empty, continue checking stop event
                continue
            except Exception as e:
                print(f"[LOOPBACK-QUEUE-CONSUMER] Unexpected error: {e}")
                time.sleep(0.1)

        print("[LOOPBACK-QUEUE-CONSUMER] Consumer thread exiting (stop event set)")
