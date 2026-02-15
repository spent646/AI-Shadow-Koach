"""Tests for loopback silence detection and warnings."""

import pytest
import time
import struct
from backend.audio_diagnostics import AudioDiagnostics


class TestAudioDiagnosticsRMS:
    """Test RMS computation for audio diagnostics."""
    
    def test_compute_rms_silence(self):
        """Test RMS computation for silent audio (zeros)."""
        # Create silent audio (all zeros)
        silent_audio = struct.pack('<1000h', *([0] * 1000))
        rms = AudioDiagnostics.compute_rms_int16(silent_audio)
        assert rms == 0.0
    
    def test_compute_rms_loud_audio(self):
        """Test RMS computation for loud audio."""
        # Create loud audio (max amplitude)
        loud_audio = struct.pack('<100h', *([10000] * 100))
        rms = AudioDiagnostics.compute_rms_int16(loud_audio)
        assert rms > 1000.0  # Should be high
    
    def test_compute_rms_empty_audio(self):
        """Test RMS computation for empty audio."""
        empty_audio = b''
        rms = AudioDiagnostics.compute_rms_int16(empty_audio)
        assert rms == 0.0
    
    def test_is_silence_detection(self):
        """Test silence detection with threshold."""
        # Below threshold
        assert AudioDiagnostics.is_silence(50.0, threshold=100.0) is True
        
        # Above threshold
        assert AudioDiagnostics.is_silence(150.0, threshold=100.0) is False
        
        # At threshold
        assert AudioDiagnostics.is_silence(100.0, threshold=100.0) is False


class TestProlongedSilenceDetection:
    """Test prolonged silence detection and warnings."""
    
    def test_no_warning_for_short_silence(self):
        """Test that short silence doesn't trigger warning."""
        diag = AudioDiagnostics(log_interval_seconds=1.0)
        
        # Silent for 3 seconds (below 5s threshold)
        for _ in range(3):
            warning = diag.check_prolonged_silence("B", is_silent=True, bytes_per_sec=30000)
            time.sleep(0.1)  # Small delay to simulate time passage
            assert warning is None
    
    def test_warning_for_prolonged_silence_with_data(self):
        """Test that prolonged silence with data flow triggers warning."""
        diag = AudioDiagnostics(log_interval_seconds=1.0)
        
        # Simulate 6 seconds of silence with data flowing
        warnings = []
        start_time = time.time()
        
        while time.time() - start_time < 6.5:
            warning = diag.check_prolonged_silence("B", is_silent=True, bytes_per_sec=30000)
            if warning:
                warnings.append(warning)
            time.sleep(1.0)
        
        # Should have at least one warning
        assert len(warnings) >= 1
        assert "AUDIO-WARNING" in warnings[0]
        assert "Silent for" in warnings[0]
    
    def test_no_warning_without_data_flow(self):
        """Test that silence without data flow doesn't trigger warning."""
        diag = AudioDiagnostics(log_interval_seconds=1.0)
        
        # Simulate silence without data (bytes_per_sec low)
        for _ in range(6):
            warning = diag.check_prolonged_silence("B", is_silent=True, bytes_per_sec=5000)
            time.sleep(1.0)
            assert warning is None  # No warning when data isn't flowing
    
    def test_silence_resets_when_audio_detected(self):
        """Test that silence duration resets when audio is detected."""
        diag = AudioDiagnostics(log_interval_seconds=1.0)
        
        # Silent for 4 seconds
        for _ in range(4):
            diag.check_prolonged_silence("B", is_silent=True, bytes_per_sec=30000)
            time.sleep(1.0)
        
        # Audio detected (resets counter)
        diag.check_prolonged_silence("B", is_silent=False, bytes_per_sec=30000)
        
        # Silent again for 4 seconds (should not trigger warning)
        warnings = []
        for _ in range(4):
            warning = diag.check_prolonged_silence("B", is_silent=True, bytes_per_sec=30000)
            if warning:
                warnings.append(warning)
            time.sleep(1.0)
        
        # Should not have triggered warning yet (counter was reset)
        assert len(warnings) == 0
    
    def test_warning_rate_limiting(self):
        """Test that warnings are rate-limited to once per 30 seconds."""
        diag = AudioDiagnostics(log_interval_seconds=1.0)
        
        # Trigger prolonged silence
        warnings = []
        for _ in range(8):
            warning = diag.check_prolonged_silence("B", is_silent=True, bytes_per_sec=30000)
            if warning:
                warnings.append(warning)
            time.sleep(1.0)
        
        # Should only have one warning (rate limited)
        assert len(warnings) <= 1
    
    def test_separate_streams_tracked_independently(self):
        """Test that streams A and B are tracked independently."""
        diag = AudioDiagnostics(log_interval_seconds=1.0)
        
        # Stream A silent
        for _ in range(6):
            diag.check_prolonged_silence("A", is_silent=True, bytes_per_sec=30000)
            time.sleep(1.0)
        
        # Stream B should not be affected
        warning_b = diag.check_prolonged_silence("B", is_silent=True, bytes_per_sec=30000)
        assert warning_b is None  # B hasn't been silent long enough


class TestAudioDiagnosticsStats:
    """Test audio statistics logging."""
    
    def test_log_audio_stats_returns_stats_dict(self):
        """Test that log_audio_stats returns stats dictionary."""
        diag = AudioDiagnostics(log_interval_seconds=1.0)
        
        # Create test audio
        audio_data = struct.pack('<1000h', *([5000] * 1000))
        
        stats = diag.log_audio_stats("A", audio_data, force=True)
        
        assert stats is not None
        assert "rms" in stats
        assert "min_sample" in stats
        assert "max_sample" in stats
        assert "is_silent" in stats
        assert "num_samples" in stats
        assert stats["num_samples"] == 1000
    
    def test_log_audio_stats_rate_limiting(self):
        """Test that stats logging is rate-limited."""
        diag = AudioDiagnostics(log_interval_seconds=5.0)
        
        audio_data = struct.pack('<100h', *([5000] * 100))
        
        # First call should return stats
        stats1 = diag.log_audio_stats("A", audio_data)
        assert stats1 is not None
        
        # Immediate second call should be rate-limited
        stats2 = diag.log_audio_stats("A", audio_data)
        assert stats2 is None
        
        # Wait for rate limit
        time.sleep(5.5)
        
        # Third call should return stats
        stats3 = diag.log_audio_stats("A", audio_data)
        assert stats3 is not None
    
    def test_log_audio_stats_force_bypasses_rate_limit(self):
        """Test that force=True bypasses rate limiting."""
        diag = AudioDiagnostics(log_interval_seconds=5.0)
        
        audio_data = struct.pack('<100h', *([5000] * 100))
        
        # First call
        stats1 = diag.log_audio_stats("A", audio_data)
        assert stats1 is not None
        
        # Second call with force=True should work immediately
        stats2 = diag.log_audio_stats("A", audio_data, force=True)
        assert stats2 is not None


class TestAudioDiagnosticsPeakDetection:
    """Test peak sample detection."""
    
    def test_get_peak_int16(self):
        """Test peak detection returns min and max samples."""
        # Create audio with known peaks
        samples = [-10000, -5000, 0, 5000, 10000]
        audio_data = struct.pack(f'<{len(samples)}h', *samples)
        
        min_sample, max_sample = AudioDiagnostics.get_peak_int16(audio_data)
        
        assert min_sample == -10000
        assert max_sample == 10000
    
    def test_get_peak_empty_audio(self):
        """Test peak detection on empty audio."""
        empty_audio = b''
        min_sample, max_sample = AudioDiagnostics.get_peak_int16(empty_audio)
        assert min_sample == 0
        assert max_sample == 0


class TestIntegrationScenarios:
    """Test real-world integration scenarios."""
    
    def test_loopback_silent_while_bytes_flowing_scenario(self):
        """Simulate real scenario: loopback captures silence while YouTube plays."""
        diag = AudioDiagnostics(log_interval_seconds=1.0)
        
        # Simulate loopback receiving silent audio despite high byte rate
        silent_audio = struct.pack('<1000h', *([0] * 1000))  # Silent
        
        warnings_emitted = []
        
        # Simulate 8 seconds of operation
        for i in range(8):
            # Log stats (simulates consumer thread)
            stats = diag.log_audio_stats("B", silent_audio, force=True)
            
            # Check for prolonged silence (simulates consumer thread)
            warning = diag.check_prolonged_silence("B", stats["is_silent"], bytes_per_sec=35000)
            if warning:
                warnings_emitted.append(warning)
            
            time.sleep(1.0)
        
        # Should have emitted warning after 5+ seconds
        assert len(warnings_emitted) > 0
        assert "Check output device routing" in warnings_emitted[0]
    
    def test_normal_operation_no_false_warnings(self):
        """Test that normal audio doesn't trigger false warnings."""
        diag = AudioDiagnostics(log_interval_seconds=1.0)
        
        # Simulate normal audio (not silent)
        normal_audio = struct.pack('<1000h', *([5000, -5000] * 500))
        
        warnings_emitted = []
        
        # Simulate 10 seconds of normal operation
        for _ in range(10):
            stats = diag.log_audio_stats("B", normal_audio, force=True)
            warning = diag.check_prolonged_silence("B", stats["is_silent"], bytes_per_sec=35000)
            if warning:
                warnings_emitted.append(warning)
            time.sleep(0.5)
        
        # Should not emit any warnings
        assert len(warnings_emitted) == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
