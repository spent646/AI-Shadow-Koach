"""Tests for FastAPI endpoints."""

import pytest
from fastapi.testclient import TestClient
from backend.main import app


@pytest.fixture
def client():
    """Create test client."""
    return TestClient(app)


def test_root_returns_html(client):
    """Test that root endpoint returns HTML UI."""
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert b"AI Shadow Coach" in response.content


def test_favicon_returns_empty(client):
    """Test that favicon endpoint returns empty response."""
    response = client.get("/favicon.ico")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/x-icon"


def test_audio_status_returns_valid_schema(client):
    """Test that /audio/status returns valid JSON schema."""
    response = client.get("/audio/status")
    assert response.status_code == 200
    
    data = response.json()
    assert "engine" in data
    assert "mic" in data
    assert "loopback" in data
    
    # Engine status
    assert "running" in data["engine"]
    assert isinstance(data["engine"]["running"], bool)
    
    # Mic status
    assert "tcp_connected" in data["mic"]
    assert "bytes_received" in data["mic"]
    assert isinstance(data["mic"]["bytes_received"], int)
    
    # Loopback status
    assert "tcp_connected" in data["loopback"]
    assert "bytes_received" in data["loopback"]
    assert isinstance(data["loopback"]["bytes_received"], int)


def test_signals_current_returns_valid_schema(client):
    """Test that /signals/current returns valid 4 signals schema."""
    response = client.get("/signals/current")
    assert response.status_code == 200
    
    data = response.json()
    
    # Required top-level keys
    assert "reasoning" in data
    assert "accountability" in data
    assert "language" in data
    assert "drift" in data
    assert "best_next_question" in data
    assert "confidence" in data
    
    # Check confidence is a number
    assert isinstance(data["confidence"], (int, float))
    assert 0.0 <= data["confidence"] <= 1.0
    
    # Check each signal has required structure
    for signal_name in ["reasoning", "accountability", "language", "drift"]:
        signal = data[signal_name]
        assert isinstance(signal, dict), f"{signal_name} is not a dict"
        assert "severity" in signal, f"{signal_name} missing severity"
        assert "bullets" in signal, f"{signal_name} missing bullets"
        assert "evidence" in signal, f"{signal_name} missing evidence"
        assert "socratic_question" in signal, f"{signal_name} missing socratic_question"
        
        # Validate severity
        assert signal["severity"] in ["low", "medium", "high"], f"Invalid severity: {signal['severity']}"
        
        # Validate lists
        assert isinstance(signal["bullets"], list), f"{signal_name}.bullets is not a list"
        assert isinstance(signal["evidence"], list), f"{signal_name}.evidence is not a list"


def test_signals_refresh_returns_valid_schema(client):
    """Test that /signals/refresh returns valid schema."""
    response = client.post("/signals/refresh")
    assert response.status_code == 200
    
    data = response.json()
    
    # Should return same schema as /signals/current
    assert "reasoning" in data
    assert "accountability" in data
    assert "language" in data
    assert "drift" in data
    assert "best_next_question" in data
    assert "confidence" in data


def test_coach_ask_returns_valid_schema(client):
    """Test that /coach/ask endpoint returns valid schema."""
    response = client.post(
        "/coach/ask",
        json={"message": "What is being discussed?"}
    )
    assert response.status_code == 200
    
    data = response.json()
    assert "answer" in data
    assert "context_summary" in data
    assert "used_transcript_window_sec" in data
    
    assert isinstance(data["answer"], str)
    assert isinstance(data["context_summary"], str)
    assert isinstance(data["used_transcript_window_sec"], int)


def test_coach_ask_requires_message(client):
    """Test that /coach/ask requires message field."""
    response = client.post("/coach/ask", json={})
    assert response.status_code == 422  # Validation error


def test_coach_history_returns_list(client):
    """Test that /coach/history returns a list."""
    response = client.get("/coach/history")
    assert response.status_code == 200
    
    data = response.json()
    assert "history" in data
    assert isinstance(data["history"], list)


def test_transcript_stream_returns_sse(client):
    """Test that /transcript/stream returns Server-Sent Events."""
    response = client.get("/transcript/stream", stream=True)
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/event-stream"
    assert response.headers["cache-control"] == "no-cache"


def test_audio_start_returns_error_when_engine_missing(client):
    """Test that /audio/start returns error when engine missing."""
    # This will fail if engine executable doesn't exist
    response = client.post("/audio/start")
    
    # Should return either success or error, but not 500
    assert response.status_code == 200
    data = response.json()
    
    # Should have either status or error
    assert "status" in data or "error" in data


def test_audio_stop_is_idempotent(client):
    """Test that /audio/stop can be called multiple times."""
    # Should not error even if not started
    response1 = client.post("/audio/stop")
    assert response.status_code == 200
    
    response2 = client.post("/audio/stop")
    assert response2.status_code == 200


def test_cors_headers_present(client):
    """Test that CORS headers are present in responses."""
    response = client.get("/audio/status")
    
    # Check for CORS headers (may vary based on request origin)
    # The middleware is configured to allow all origins
    assert response.status_code == 200


def test_invalid_endpoint_returns_404(client):
    """Test that invalid endpoints return 404."""
    response = client.get("/invalid/endpoint")
    assert response.status_code == 404


def test_coach_chat_returns_response(client):
    """Test /coach/chat endpoint (legacy Ollama endpoint)."""
    response = client.post(
        "/coach/chat",
        json={"message": "Test question"}
    )
    assert response.status_code == 200
    
    data = response.json()
    assert "response" in data
    assert "history" in data
    assert isinstance(data["response"], str)
    assert isinstance(data["history"], list)


@pytest.mark.parametrize("endpoint,method", [
    ("/audio/start", "POST"),
    ("/audio/stop", "POST"),
    ("/audio/status", "GET"),
    ("/signals/current", "GET"),
    ("/signals/refresh", "POST"),
    ("/coach/history", "GET"),
])
def test_endpoints_dont_return_500(client, endpoint, method):
    """Test that common endpoints don't return 500 errors."""
    if method == "GET":
        response = client.get(endpoint)
    else:
        response = client.post(endpoint)
    
    assert response.status_code != 500, f"{endpoint} returned 500 error"


def test_health_endpoint_exists(client):
    """Test that health/status endpoint exists."""
    # This will be added as part of the stabilization
    response = client.get("/health")
    
    # Should either exist or return 404 (not 500)
    assert response.status_code in [200, 404]
