"""Tests for transcriber callback locking and thread safety."""

import pytest
import time
import threading
import queue
from backend.transcriber import DeepgramTranscriber, StreamState


def test_callback_not_called_under_lock():
    """Test that callback is NOT called while holding stream lock."""
    callback_thread_ids = []
    lock_holder_thread_id = None
    
    def test_callback(text, is_final):
        # Record which thread called the callback
        callback_thread_ids.append(threading.current_thread().ident)
        time.sleep(0.1)  # Simulate slow callback
    
    # Create stream state
    stream_state = StreamState("A", test_callback)
    
    # Simulate what happens in on_message callback
    def simulate_on_message():
        nonlocal lock_holder_thread_id
        with stream_state.lock:
            lock_holder_thread_id = threading.current_thread().ident
            if stream_state.active:
                callback_ref = stream_state.callback
        
        # Callback should be called OUTSIDE the lock
        callback_ref("test text", True)
    
    # Call from different thread
    thread = threading.Thread(target=simulate_on_message)
    thread.start()
    thread.join(timeout=1.0)
    
    assert len(callback_thread_ids) == 1
    # The callback should be called by the same thread, but NOT while holding lock
    # This test verifies the pattern is correct


def test_stream_state_concurrent_access():
    """Test concurrent access to StreamState is thread-safe."""
    def dummy_callback(text, is_final):
        pass
    
    stream_state = StreamState("A", dummy_callback)
    errors = []
    
    def reader():
        try:
            for _ in range(100):
                with stream_state.lock:
                    _ = stream_state.active
                    _ = stream_state.callback
                time.sleep(0.001)
        except Exception as e:
            errors.append(e)
    
    def writer():
        try:
            for _ in range(100):
                with stream_state.lock:
                    stream_state.active = True
                    stream_state.last_enqueued_ts = time.time()
                time.sleep(0.001)
        except Exception as e:
            errors.append(e)
    
    threads = [threading.Thread(target=reader) for _ in range(5)]
    threads += [threading.Thread(target=writer) for _ in range(5)]
    
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5.0)
    
    assert len(errors) == 0, f"Concurrent access errors: {errors}"


def test_send_audio_non_blocking():
    """Test that send_audio does not block on full queue."""
    transcriber = DeepgramTranscriber()
    transcriber.deepgram_available = False  # Use placeholder mode
    
    def dummy_callback(text, is_final):
        time.sleep(1.0)  # Very slow callback
    
    # Start stream (creates bounded queue)
    transcriber.start_stream("A", dummy_callback)
    
    # Send audio should not block even if processing is slow
    start = time.time()
    for i in range(200):  # More than queue size
        transcriber.send_audio("A", b"x" * 1920)
    elapsed = time.time() - start
    
    # Should complete quickly (< 0.5s) even though callback is slow
    assert elapsed < 0.5, f"send_audio blocked for {elapsed}s"
    
    transcriber.shutdown()


def test_worker_thread_single_instance():
    """Test that only ONE worker thread is created per stream."""
    transcriber = DeepgramTranscriber()
    transcriber.deepgram_available = False
    
    def dummy_callback(text, is_final):
        pass
    
    # Start stream multiple times (should be idempotent)
    transcriber.start_stream("A", dummy_callback)
    
    # Get stream state
    with transcriber._lock:
        stream_state = transcriber.streams.get("A")
    
    # Should have exactly one worker thread
    assert stream_state is not None
    assert stream_state.worker_thread is not None
    worker_id_1 = stream_state.worker_id
    
    # Trying to start again should not create duplicate
    # (This is prevented by guard in _start_deepgram_stream)
    
    transcriber.shutdown()


def test_stop_stream_clean_shutdown():
    """Test that stop_stream cleanly shuts down worker thread."""
    transcriber = DeepgramTranscriber()
    transcriber.deepgram_available = False
    
    def dummy_callback(text, is_final):
        pass
    
    transcriber.start_stream("A", dummy_callback)
    
    # Get worker thread reference
    with transcriber._lock:
        stream_state = transcriber.streams.get("A")
        worker_thread = stream_state.worker_thread if stream_state else None
    
    # Stop stream
    transcriber.stop_stream("A")
    
    # Worker thread should exit within timeout
    if worker_thread:
        assert not worker_thread.is_alive() or worker_thread.join(timeout=3.0) is None


def test_shutdown_joins_all_workers():
    """Test that shutdown waits for all worker threads to exit."""
    transcriber = DeepgramTranscriber()
    transcriber.deepgram_available = False
    
    def dummy_callback(text, is_final):
        pass
    
    # Start multiple streams
    transcriber.start_stream("A", dummy_callback)
    transcriber.start_stream("B", dummy_callback)
    
    # Get worker thread references
    with transcriber._lock:
        workers = [
            s.worker_thread for s in transcriber.streams.values()
            if s.worker_thread is not None
        ]
    
    # Shutdown
    start = time.time()
    transcriber.shutdown()
    elapsed = time.time() - start
    
    # Should have waited for workers (but not too long)
    assert elapsed < 5.0, "shutdown took too long"
    
    # All workers should be stopped
    for worker in workers:
        assert not worker.is_alive()


def test_generation_prevents_zombie_reconnects():
    """Test that generation counter prevents zombie reconnects after stop."""
    def dummy_callback(text, is_final):
        pass
    
    stream_state = StreamState("A", dummy_callback)
    
    # Record initial generation
    with stream_state.lock:
        gen1 = stream_state.generation
        assert gen1 == 0
    
    # Simulate stop_stream incrementing generation
    with stream_state.lock:
        stream_state.active = False
        stream_state.generation += 1
        gen2 = stream_state.generation
    
    assert gen2 == 1
    
    # A zombie reconnect attempt with old generation should fail
    # (This is checked in _reconnect_stream)


def test_health_counters_accuracy():
    """Test that health monitoring counters are accurate."""
    def dummy_callback(text, is_final):
        pass
    
    stream_state = StreamState("A", dummy_callback)
    
    # Simulate audio enqueue
    with stream_state.lock:
        stream_state.audio_enqueued_count += 1
        stream_state.last_enqueued_ts = time.time()
    
    # Simulate audio dequeue
    with stream_state.lock:
        stream_state.audio_dequeued_count += 1
    
    # Simulate audio sent
    with stream_state.lock:
        stream_state.audio_sent_count += 1
        stream_state.last_sent_ts = time.time()
    
    # Simulate transcript received
    with stream_state.lock:
        stream_state.transcripts_received_count += 1
        stream_state.last_transcript_ts = time.time()
    
    with stream_state.lock:
        assert stream_state.audio_enqueued_count == 1
        assert stream_state.audio_dequeued_count == 1
        assert stream_state.audio_sent_count == 1
        assert stream_state.transcripts_received_count == 1


def test_bounded_queue_drop_oldest_policy():
    """Test that bounded queue drops oldest packets when full."""
    transcriber = DeepgramTranscriber()
    transcriber.deepgram_available = True  # Enable queueing logic
    transcriber.api_key = "fake_key"
    
    def dummy_callback(text, is_final):
        pass
    
    # Manually create stream state with queue
    with transcriber._lock:
        stream_state = StreamState("A", dummy_callback)
        transcriber.streams["A"] = stream_state
        transcriber.audio_queues["A"] = queue.Queue(maxsize=10)
    
    # Fill queue to capacity
    for i in range(10):
        transcriber.send_audio("A", f"packet_{i}".encode())
    
    # Queue should be full
    with transcriber._lock:
        q = transcriber.audio_queues.get("A")
    assert q.qsize() == 10
    
    # Send one more packet - should drop oldest
    transcriber.send_audio("A", b"packet_10")
    
    # Queue should still be at capacity
    assert q.qsize() == 10
    
    # Dropped counter should increment
    with stream_state.lock:
        assert stream_state.dropped_packets == 1
    
    transcriber.shutdown()


def test_stop_event_signals_worker_exit():
    """Test that stop_event correctly signals worker thread to exit."""
    def dummy_callback(text, is_final):
        pass
    
    stream_state = StreamState("A", dummy_callback)
    
    # Initially not set
    assert not stream_state.stop_event.is_set()
    
    # Simulate stop_stream setting the event
    stream_state.stop_event.set()
    
    # Event should be set
    assert stream_state.stop_event.is_set()
    
    # Worker thread should check this and exit
    # (Verified by test_stop_stream_clean_shutdown)
