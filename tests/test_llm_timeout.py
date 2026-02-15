"""Tests for LLM provider timeout and error handling."""

import pytest
import time
import threading
from unittest.mock import Mock, patch, MagicMock
from backend.llm_provider import GeminiProvider, MockLLMProvider


class TestGeminiProviderTimeout:
    """Test timeout behavior for Gemini provider."""
    
    def test_mock_provider_always_available(self):
        """Test that mock provider is always available."""
        provider = MockLLMProvider()
        assert provider.available is True
    
    def test_mock_provider_returns_valid_response(self):
        """Test that mock provider returns valid analysis structure."""
        provider = MockLLMProvider()
        result = provider.analyze_transcript([
            {"stream": "A", "text": "Test transcript", "ts": time.time()}
        ])
        
        # Validate structure
        assert "reasoning" in result
        assert "accountability" in result
        assert "language" in result
        assert "drift" in result
        assert "best_next_question" in result
        assert "confidence" in result
        
        # Validate signal structure
        for signal_name in ["reasoning", "accountability", "language", "drift"]:
            signal = result[signal_name]
            assert "severity" in signal
            assert "bullets" in signal
            assert "evidence" in signal
            assert "socratic_question" in signal
    
    def test_mock_provider_rotates_questions(self):
        """Test that mock provider rotates through different questions."""
        provider = MockLLMProvider()
        
        questions = set()
        for _ in range(10):
            result = provider.analyze_transcript([
                {"stream": "A", "text": "Test", "ts": time.time()}
            ])
            questions.add(result["best_next_question"])
        
        # Should have at least 2 different questions
        assert len(questions) >= 2
    
    def test_mock_provider_answer_question(self):
        """Test mock provider's answer_question method."""
        provider = MockLLMProvider()
        answer, context = provider.answer_question(
            "What is the main point?",
            [{"stream": "A", "text": "Test", "ts": time.time()}]
        )
        
        assert isinstance(answer, str)
        assert len(answer) > 0
        assert isinstance(context, str)
        assert "Mock" in answer or "Mock" in context


class TestGeminiProviderInitialization:
    """Test Gemini provider initialization and error handling."""
    
    def test_gemini_provider_without_api_key(self):
        """Test that provider handles missing API key gracefully."""
        with patch.dict('os.environ', {}, clear=True):
            provider = GeminiProvider(api_key=None, model="gemini-2.0-flash-exp")
            assert provider.available is False
    
    def test_gemini_provider_timeout_configuration(self):
        """Test that timeout is properly configured."""
        provider = GeminiProvider(api_key="fake_key", model="gemini-2.0-flash-exp")
        assert provider.timeout == 8.0
    
    def test_gemini_provider_thread_lock_exists(self):
        """Test that client lock is initialized."""
        provider = GeminiProvider(api_key="fake_key", model="gemini-2.0-flash-exp")
        assert hasattr(provider, 'client_lock')
        assert provider.client_lock is not None
        # Test that it can be used as a lock
        with provider.client_lock:
            pass  # Should not raise


class TestGeminiProviderErrorHandling:
    """Test error handling in Gemini provider."""
    
    @patch('backend.llm_provider.GeminiProvider._call_gemini_api')
    def test_timeout_returns_error_response(self, mock_call):
        """Test that timeout returns proper error response instead of crashing."""
        mock_call.side_effect = TimeoutError("Request timed out")
        
        provider = GeminiProvider(api_key="fake_key", model="gemini-2.0-flash-exp")
        provider.available = True
        provider.client = Mock()
        
        result = provider.analyze_transcript([
            {"stream": "A", "text": "Test", "ts": time.time()}
        ])
        
        # Should return error response, not crash
        assert "error" in result or result.get("best_next_question", "").startswith("Unable")
        assert result["confidence"] == 0.0
    
    @patch('backend.llm_provider.GeminiProvider._call_gemini_api')
    def test_api_error_returns_error_response(self, mock_call):
        """Test that API errors return proper error response."""
        mock_call.side_effect = ValueError("Invalid API response")
        
        provider = GeminiProvider(api_key="fake_key", model="gemini-2.0-flash-exp")
        provider.available = True
        provider.client = Mock()
        
        result = provider.analyze_transcript([
            {"stream": "A", "text": "Test", "ts": time.time()}
        ])
        
        # Should return error response with details
        assert "error" in result or "error" in result.get("best_next_question", "").lower()
        assert result["confidence"] == 0.0
    
    @patch('backend.llm_provider.GeminiProvider._call_gemini_api')
    def test_empty_transcript_returns_placeholder(self, mock_call):
        """Test that empty transcript returns placeholder response."""
        provider = GeminiProvider(api_key="fake_key", model="gemini-2.0-flash-exp")
        provider.available = True
        provider.client = Mock()
        
        result = provider.analyze_transcript([])
        
        # Should return placeholder, not call API
        mock_call.assert_not_called()
        assert result["confidence"] == 0.0
        assert "Waiting" in result["reasoning"]["bullets"][0] or "No conversation" in result["reasoning"]["bullets"][0]


class TestThreadSafety:
    """Test thread safety of LLM provider calls."""
    
    def test_mock_provider_concurrent_calls(self):
        """Test that mock provider handles concurrent calls safely."""
        provider = MockLLMProvider()
        results = []
        errors = []
        
        def call_provider():
            try:
                result = provider.analyze_transcript([
                    {"stream": "A", "text": "Test", "ts": time.time()}
                ])
                results.append(result)
            except Exception as e:
                errors.append(e)
        
        # Launch 10 concurrent threads
        threads = [threading.Thread(target=call_provider) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        # All calls should succeed
        assert len(errors) == 0
        assert len(results) == 10
        
        # All results should be valid
        for result in results:
            assert "best_next_question" in result
            assert "confidence" in result


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
