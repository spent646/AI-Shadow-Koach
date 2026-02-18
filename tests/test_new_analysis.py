"""Test new one-shot analysis endpoints."""

import time
from backend.models import TranscriptEvent


def test_transcript_utils():
    """Test transcript compression utilities."""
    from backend.transcript_utils import get_transcript_window, compress_transcript_window, count_tokens
    
    # Create test events
    events = []
    base_ts = time.time()
    for i in range(20):
        events.append(TranscriptEvent(
            ts=base_ts + i * 10,  # 10 seconds apart
            stream='A' if i % 2 == 0 else 'B',
            text=f"This is test transcript line {i}",
            is_final=True
        ))
    
    # Test get_transcript_window - last 2 minutes
    window, window_meta = get_transcript_window(events, lookback_minutes=2, speaker_filter=None)
    assert len(window) > 0
    assert len(window) <= 20  # Should get some subset of events
    assert window_meta['window_events'] == len(window)
    assert window_meta['total_events_available'] == 20
    assert window_meta['final_events_in_buffer'] == 20
    print(f"Window extraction: {len(window)} events, metadata: {window_meta}")
    
    # Test speaker filter
    window_a, meta_a = get_transcript_window(events, lookback_minutes=5, speaker_filter='A')
    assert all(e.stream == 'A' for e in window_a)
    assert meta_a['speaker_filter'] == 'A'
    
    # Test compression
    compressed, compress_meta = compress_transcript_window(events)
    assert len(compressed) > 0
    assert '[Speaker A]' in compressed or '[Speaker B]' in compressed
    assert compress_meta['events_count'] == 20
    assert compress_meta['full_tokens'] > 0
    print(f"Compression: {compress_meta['events_count']} events -> {compress_meta['full_tokens']} tokens")
    
    # Test token counting
    token_count = count_tokens(compressed)
    assert token_count > 0
    print(f"Compressed transcript: {token_count} tokens")
    
    # Test empty window scenario
    window_empty, meta_empty = get_transcript_window([], lookback_minutes=5, speaker_filter=None)
    assert len(window_empty) == 0
    assert meta_empty['total_events_available'] == 0
    print(f"Empty window test passed: {meta_empty}")


def test_results_store():
    """Test results store functionality."""
    from backend.results_store import ResultsStore
    
    store = ResultsStore()
    
    # Add result
    result_id = store.add_result(
        tool='socratic',
        lookback_minutes=3.0,
        speaker_filter=None,
        result={'question': 'Test question?', 'targets': ['assumption']}
    )
    
    assert result_id is not None
    
    # Get results
    results = store.get_results('socratic')
    assert len(results) == 1
    assert results[0]['id'] == result_id
    assert results[0]['result']['question'] == 'Test question?'
    
    # Delete result
    success = store.delete_result('socratic', result_id)
    assert success is True
    
    results = store.get_results('socratic')
    assert len(results) == 0
    
    # Clear tool
    store.add_result('factcheck', 5.0, 'A', {'claims': []})
    store.add_result('factcheck', 3.0, 'B', {'claims': []})
    
    count = store.clear_tool('factcheck')
    assert count == 2
    
    results = store.get_results('factcheck')
    assert len(results) == 0


def test_llm_provider():
    """Test new LLM provider structure."""
    from backend.llm_provider import get_provider
    
    provider = get_provider()
    assert provider is not None
    
    # Test mock provider methods exist
    assert hasattr(provider, 'analyze_socratic')
    assert hasattr(provider, 'analyze_factcheck')
    assert hasattr(provider, 'analyze_goodfaith')
    assert hasattr(provider, 'analyze_steelman')
    assert hasattr(provider, 'analyze_fallacy')
    assert hasattr(provider, 'analyze_changemind')
    
    # Test mock analysis
    if hasattr(provider, 'call_count'):  # Mock provider
        result = provider.analyze_socratic("Test transcript")
        assert 'question' in result
        assert result['question'] is not None


def test_analysis_endpoints(client):
    """Test analysis API endpoints."""
    # Test socratic endpoint
    response = client.post('/analyze/socratic', json={
        'lookback_minutes': 3,
        'speaker_filter': None
    })
    
    # Will fail with "No transcript available" but endpoint exists
    data = response.json()
    assert 'error' in data or 'result' in data
    
    # Test get results
    response = client.get('/analyze/socratic')
    assert response.status_code == 200
    data = response.json()
    assert 'results' in data


if __name__ == '__main__':
    # Run basic tests
    print("Testing transcript utils...")
    test_transcript_utils()
    print("✓ Transcript utils work")
    
    print("\nTesting results store...")
    test_results_store()
    print("✓ Results store works")
    
    print("\nTesting LLM provider...")
    test_llm_provider()
    print("✓ LLM provider works")
    
    print("\nAll tests passed!")
