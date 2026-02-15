"""Pytest configuration and fixtures."""

import pytest
from typing import AsyncGenerator
from fastapi.testclient import TestClient


# Configure anyio to only use asyncio backend
@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


@pytest.fixture
def test_client():
    """Create a test client for the FastAPI app."""
    from backend.main import app
    
    with TestClient(app) as client:
        yield client


@pytest.fixture
def mock_transcript_events():
    """Create mock transcript events for testing."""
    import time
    from backend.models import TranscriptEvent
    
    return [
        TranscriptEvent(ts=time.time(), stream="A", text="Hello world", is_final=True),
        TranscriptEvent(ts=time.time() + 1, stream="B", text="Hi there", is_final=True),
        TranscriptEvent(ts=time.time() + 2, stream="A", text="How are you?", is_final=True),
    ]
